"""Measurements taken from the portrait before the AI reads it.

These numbers serve two purposes:

* a photo check that runs at upload, before the customer pays, so nobody is
  charged for a photo that cannot be read (no face, several faces, too dark,
  blurred, face too small, head turned too far);
* concrete, repeatable measurements (symmetry index, eye and mouth line tilt,
  facial proportions) that ground the AI text and appear as figures in the
  report.

Faces and five landmarks (eyes, nose tip, mouth corners) come from OpenCV's
YuNet detector (MIT licence, models/face_detection_yunet_2023mar.onnx, 230 KB).
Everything runs locally; nothing here leaves the server.
"""
import logging
import math
import os

import cv2
import numpy as np

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models',
                          'face_detection_yunet_2023mar.onnx')

# Photo-check thresholds. They are deliberately lenient: the goal is to stop
# photos that cannot produce a useful report, not to demand studio quality.
MIN_FACE_SHARE = 2.0        # % of the image the face box must cover
MIN_BRIGHTNESS = 45         # mean grey level of the face, 0-255
MAX_BRIGHTNESS = 235
MIN_SHARPNESS = 15.0        # variance of the Laplacian on the face crop
MAX_YAW = 0.16              # nose offset from the eye midpoint / eye distance
MAX_DETECT_SIDE = 1280      # detection runs on a downscaled copy


def _detect(image):
    """Return [(box, landmarks, score)] in original-image coordinates."""
    h, w = image.shape[:2]
    scale = min(1.0, MAX_DETECT_SIDE / float(max(h, w)))
    small = cv2.resize(image, (int(w * scale), int(h * scale))) if scale < 1 else image
    sh, sw = small.shape[:2]
    detector = cv2.FaceDetectorYN.create(MODEL_PATH, '', (sw, sh), 0.75, 0.3, 50)
    _, faces = detector.detect(small)
    found = []
    for row in (faces if faces is not None else []):
        values = row[:14] / scale
        box = tuple(float(v) for v in values[:4])
        points = [(float(values[4 + 2 * i]), float(values[5 + 2 * i])) for i in range(5)]
        found.append((box, points, float(row[14])))
    return found


def _angle(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def _geometry(box, points):
    """Proportions and left/right balance from the five landmarks.

    YuNet order: right eye, left eye (as seen in the photo: left then right
    on the image), nose tip, right mouth corner, left mouth corner.
    """
    eye_a, eye_b, nose, mouth_a, mouth_b = points
    eye_mid = ((eye_a[0] + eye_b[0]) / 2, (eye_a[1] + eye_b[1]) / 2)
    mouth_mid = ((mouth_a[0] + mouth_b[0]) / 2, (mouth_a[1] + mouth_b[1]) / 2)
    eye_dist = math.dist(eye_a, eye_b) or 1.0
    eye_tilt = _angle(eye_a, eye_b)
    mouth_tilt = _angle(mouth_a, mouth_b)

    # Express positions in a frame aligned with the eye line, so that head
    # roll does not count as asymmetry.
    rad = math.radians(-eye_tilt)

    def local(p):
        dx, dy = p[0] - eye_mid[0], p[1] - eye_mid[1]
        return (dx * math.cos(rad) - dy * math.sin(rad), dx * math.sin(rad) + dy * math.cos(rad))

    nose_l = local(nose)
    mouth_l = local(mouth_mid)
    ma, mb = local(mouth_a), local(mouth_b)
    nose_offset = nose_l[0] / eye_dist            # yaw / midline deviation
    mouth_offset = mouth_l[0] / eye_dist
    mouth_roll = mouth_tilt - eye_tilt            # mouth line vs eye line
    corner_height_diff = (mb[1] - ma[1]) / eye_dist
    # Distances of each mouth corner from the facial midline.
    corner_balance = (abs(ma[0] - nose_l[0]) - abs(mb[0] - nose_l[0])) / eye_dist

    deviation = (abs(nose_offset) * 0.9 + abs(mouth_offset - nose_offset) * 1.4
                 + abs(math.radians(mouth_roll)) * 1.2 + abs(corner_balance) * 0.8)
    symmetry = int(max(55, min(99, round(100 - deviation * 100))))

    face_w, face_h = box[2], box[3]
    return {
        'symmetry_index': symmetry,
        'eye_line_tilt_degrees': round(eye_tilt, 1),
        'mouth_line_vs_eye_line_degrees': round(mouth_roll, 1),
        'nose_offset_from_midline': round(nose_offset, 3),
        'mouth_offset_from_midline': round(mouth_offset, 3),
        'mouth_corner_height_difference': round(corner_height_diff, 3),
        'face_width_to_height': round(face_w / face_h, 3) if face_h else None,
        'eye_distance_to_face_width': round(eye_dist / face_w, 3) if face_w else None,
        'mouth_width_to_eye_distance': round(math.dist(mouth_a, mouth_b) / eye_dist, 3),
        'eyes_to_mouth_to_eye_distance': round(mouth_l[1] / eye_dist, 3),
        'nose_position_between_eyes_and_mouth': round(nose_l[1] / mouth_l[1], 3) if mouth_l[1] else None,
        'head_turn': 'frontal' if abs(nose_offset) <= 0.08 else ('slight' if abs(nose_offset) <= MAX_YAW else 'turned'),
    }


def measure_portrait(image_path):
    """Return measurements for the main face, or None if the file is unreadable.

    The result always carries ``photo_check`` with ``ok`` and a machine
    readable ``problem`` key that the API turns into a localized message.
    """
    try:
        image = cv2.imread(image_path)
        if image is None:
            return None
        ih, iw = image.shape[:2]
        faces = _detect(image)
        if not faces:
            return {'face_detected': False, 'photo_check': {'ok': False, 'problem': 'no_face'}}
        largest = max(b[2] * b[3] for b, _, _ in faces)
        main = [f for f in faces if f[0][2] * f[0][3] >= largest * 0.3]
        box, points, score = max(main, key=lambda f: f[0][2] * f[0][3])
        x, y, w, h = box
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(iw, int(x + w)), min(ih, int(y + h))
        crop = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        # Sharpness is measured at a fixed size so big photos are not favoured.
        crop_norm = cv2.resize(crop, (256, int(256 * crop.shape[0] / max(1, crop.shape[1]))))
        share = (w * h) / float(iw * ih) * 100
        brightness = float(np.mean(crop))
        sharpness = float(cv2.Laplacian(crop_norm, cv2.CV_64F).var())

        data = {
            'face_detected': True,
            'faces_in_photo': len(main),
            'detection_confidence': round(score, 2),
            'face_area_percentage': round(share, 1),
            'brightness': round(brightness, 1),
            'sharpness': round(sharpness, 1),
        }
        data.update(_geometry(box, points))
        # Landmark detectors have a small left/right bias. Measuring the
        # mirrored photo too and averaging the index removes most of it.
        mirrored = _detect(cv2.flip(image, 1))
        if mirrored:
            mbox, mpoints, _ = max(mirrored, key=lambda f: f[0][2] * f[0][3])
            mirror_index = _geometry(mbox, mpoints)['symmetry_index']
            data['symmetry_index'] = int(round((data['symmetry_index'] + mirror_index) / 2))

        problem = None
        if len(main) > 1:
            problem = 'several_faces'
        elif share < MIN_FACE_SHARE:
            problem = 'face_too_small'
        elif brightness < MIN_BRIGHTNESS:
            problem = 'too_dark'
        elif brightness > MAX_BRIGHTNESS:
            problem = 'too_bright'
        elif sharpness < MIN_SHARPNESS:
            problem = 'blurry'
        elif data['head_turn'] == 'turned':
            problem = 'head_turned'
        data['photo_check'] = {'ok': problem is None, 'problem': problem}
        return data
    except Exception:
        logging.exception('Portrait measurement failed')
        return None


def ai_context(data):
    """The subset of measurements worth giving the AI as grounding."""
    if not data:
        return {}
    keys = ('symmetry_index', 'eye_line_tilt_degrees', 'mouth_line_vs_eye_line_degrees',
            'nose_offset_from_midline', 'mouth_corner_height_difference', 'face_width_to_height',
            'eye_distance_to_face_width', 'mouth_width_to_eye_distance',
            'eyes_to_mouth_to_eye_distance', 'nose_position_between_eyes_and_mouth', 'head_turn',
            'brightness', 'sharpness')
    return {k: data[k] for k in keys if data.get(k) is not None}
