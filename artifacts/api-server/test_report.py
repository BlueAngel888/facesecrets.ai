"""Tests for the photo check, the AI report pipeline, the PDF and the web flow."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

os.environ.setdefault('SESSION_SECRET', 'report-test-secret-0123456789abcdef')

import app as face_app  # noqa: E402
import face_metrics  # noqa: E402
import openai_service  # noqa: E402
from pdf_service import generate_analysis_pdf  # noqa: E402
from report_i18n import LABELS  # noqa: E402

FIXTURES = Path(__file__).with_name('test_fixtures')
PORTRAIT = FIXTURES / 'portrait.jpg'


def sample_raw():
    return json.loads((FIXTURES / 'sample_report_ro.json').read_text(encoding='utf-8'))


def write_variant(transform, suffix='.jpg'):
    image = cv2.imread(str(PORTRAIT))
    handle = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    handle.close()
    cv2.imwrite(handle.name, transform(image))
    return handle.name


class PhotoCheckTest(unittest.TestCase):
    def test_clear_portrait_passes_with_measurements(self):
        data = face_metrics.measure_portrait(str(PORTRAIT))
        self.assertTrue(data['photo_check']['ok'])
        self.assertEqual(data['faces_in_photo'], 1)
        self.assertTrue(80 <= data['symmetry_index'] <= 99)
        self.assertEqual(data['head_turn'], 'frontal')
        self.assertIn('eye_line_tilt_degrees', face_metrics.ai_context(data))

    def test_problem_photos_are_named(self):
        cases = {
            'blurry': lambda im: cv2.GaussianBlur(im, (41, 41), 0),
            'too_dark': lambda im: (im * 0.25).astype(np.uint8),
            'several_faces': lambda im: np.hstack([im, im]),
            'face_too_small': lambda im: cv2.copyMakeBorder(im, 1400, 1400, 1400, 1400, cv2.BORDER_REPLICATE),
            'no_face': lambda im: np.full_like(im, 180),
        }
        for problem, transform in cases.items():
            with self.subTest(problem=problem):
                path = write_variant(transform)
                try:
                    self.assertEqual(face_metrics.measure_portrait(path)['photo_check']['problem'], problem)
                finally:
                    os.remove(path)

    def test_head_roll_does_not_count_as_asymmetry(self):
        def rotate(image):
            h, w = image.shape[:2]
            return cv2.warpAffine(image, cv2.getRotationMatrix2D((w / 2, h / 2), 10, 1), (w, h),
                                  borderMode=cv2.BORDER_REPLICATE)
        path = write_variant(rotate)
        try:
            rotated = face_metrics.measure_portrait(path)
        finally:
            os.remove(path)
        straight = face_metrics.measure_portrait(str(PORTRAIT))
        self.assertLessEqual(abs(rotated['symmetry_index'] - straight['symmetry_index']), 6)


def fake_completion(payload, finish_reason='stop'):
    message = SimpleNamespace(content=json.dumps(payload, ensure_ascii=False), refusal=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish_reason)])


class AiReportTest(unittest.TestCase):
    def client_for(self, raw):
        first = {'features': [f for f in raw['features'] if f['key'] in openai_service.FEATURE_GROUPS[0]]}
        second = {'image_quality': raw['image_quality'],
                  'features': [f for f in raw['features'] if f['key'] in openai_service.FEATURE_GROUPS[1]]}
        holistic = {k: v for k, v in raw.items() if k not in ('features', 'image_quality')}

        def create(**kwargs):
            prompt = kwargs['messages'][0]['content'][0]['text']
            if '"letter"' in prompt:
                return fake_completion(holistic)
            return fake_completion(second if '"image_quality"' in prompt else first)

        client = MagicMock()
        client.chat.completions.create.side_effect = create
        return client

    def test_three_answers_merge_into_a_complete_report(self):
        raw = sample_raw()
        with patch.object(openai_service, 'get_ai_client', return_value=self.client_for(raw)):
            report = openai_service.analyze_face_with_ai(str(PORTRAIT), 'ro',
                                                         face_metrics.measure_portrait(str(PORTRAIT)))
        self.assertNotIn('error', report)
        self.assertEqual(report['schema_version'], 2)
        self.assertEqual([f['key'] for f in report['features']], list(openai_service.FEATURE_KEYS))
        self.assertTrue(report['symmetry']['index'])
        self.assertEqual(len(report['plan_7_days']), 7)
        # Older mobile builds still find their keys.
        self.assertTrue(report['recomandari_dezvoltare'])
        self.assertEqual(len(report['tips_long_term']), 7)

    def test_prompt_is_in_the_customer_language_and_safe(self):
        prompt = openai_service._holistic_prompt('ro', {'symmetry_index': 90})
        self.assertIn('Write EVERY text value in Romanian', prompt)
        self.assertIn('Never infer or mention ethnicity', prompt)
        self.assertIn('STYLE EXAMPLE', prompt)

    def test_incomplete_answer_is_an_error_not_a_thin_report(self):
        client = MagicMock()
        client.chat.completions.create.return_value = fake_completion({'features': []})
        with patch.object(openai_service, 'get_ai_client', return_value=client):
            report = openai_service.analyze_face_with_ai(str(PORTRAIT), 'en', {})
        self.assertEqual(report.get('error'), 'Analysis failed')

    def test_cut_off_answer_is_retried(self):
        raw = sample_raw()
        good = self.client_for(raw)
        calls = {'n': 0}

        def flaky(**kwargs):
            calls['n'] += 1
            if calls['n'] == 1:
                return fake_completion({}, finish_reason='length')
            return good.chat.completions.create(**kwargs)

        client = MagicMock()
        client.chat.completions.create.side_effect = flaky
        with patch.object(openai_service, 'get_ai_client', return_value=client):
            report = openai_service.analyze_face_with_ai(str(PORTRAIT), 'ro', {})
        self.assertNotIn('error', report)
        self.assertEqual(calls['n'], 4)

    def test_normalize_survives_garbage(self):
        report = openai_service.normalize_report({'features': [None, {'key': 'unknown'}, {'key': 'eyes', 'confidence': 'sure'}],
                                                  'symmetry': 'x', 'life_areas': 'y', 'plan_7_days': [1, 2]})
        self.assertEqual([f['key'] for f in report['features']], ['eyes'])
        self.assertEqual(report['features'][0]['confidence'], 'medium')
        self.assertEqual(report['plan_7_days'], [])


class PdfTest(unittest.TestCase):
    def test_every_language_renders(self):
        report = openai_service.normalize_report(sample_raw(), face_metrics.ai_context(
            face_metrics.measure_portrait(str(PORTRAIT))))
        for language in LABELS:
            with self.subTest(language=language), tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, 'report.pdf')
                generate_analysis_pdf(report, path, language)
                data = Path(path).read_bytes()
                self.assertTrue(data.startswith(b'%PDF'))
                self.assertGreater(data.count(b'/Type /Page'), 10)

    def test_labels_are_complete_in_every_language(self):
        for language, values in LABELS.items():
            with self.subTest(language=language):
                self.assertEqual(set(values), set(LABELS['en']))

    def test_legacy_and_error_payloads_render(self):
        with tempfile.TemporaryDirectory() as folder:
            generate_analysis_pdf({'executive_summary': 'Old', 'analiza_trasaturi': {'ochii': 'text'}},
                                  os.path.join(folder, 'a.pdf'), 'en')
            generate_analysis_pdf({'error': 'Analysis failed', 'message': 'busy'}, os.path.join(folder, 'b.pdf'), 'ro')


class WebFlowTest(unittest.TestCase):
    def setUp(self):
        face_app.app.config['TESTING'] = True
        self.client = face_app.app.test_client()
        self.headers = {'Origin': 'http://localhost'}
        face_app._rate_limit_events.clear()

    def upload(self, path=PORTRAIT):
        with open(path, 'rb') as handle:
            return self.client.post('/api/upload', data={'file': (io.BytesIO(handle.read()), 'portrait.jpg'), 'language': 'ro'},
                                    content_type='multipart/form-data', headers=self.headers)

    def test_photo_without_face_is_refused_before_payment(self):
        path = write_variant(lambda im: np.full_like(im, 180))
        try:
            response = self.upload(path)
        finally:
            os.remove(path)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.get_json()['problem'], 'no_face')
        with self.client.session_transaction() as session:
            self.assertNotIn('uploaded_file', session)

    def test_paid_failure_keeps_photo_for_a_free_retry_then_report_downloads_twice(self):
        self.assertEqual(self.upload().status_code, 200)
        with self.client.session_transaction() as session:
            session['stripe_session_id'] = 'cs_test_1'
            uploaded = session['uploaded_file']
        paid = SimpleNamespace(payment_status='paid')
        report = openai_service.normalize_report(sample_raw(), {'symmetry_index': 91})
        with patch.object(face_app.stripe.checkout.Session, 'retrieve', return_value=paid), \
             patch.object(face_app, 'analyze_face_with_ai', return_value={'error': 'Analysis failed', 'message': 'busy'}):
            failed = self.client.get('/api/success?session_id=cs_test_1').get_json()
        self.assertEqual(failed['page'], 'error')
        self.assertEqual(failed['retry_url'], '/success?session_id=cs_test_1')
        self.assertTrue(os.path.exists(face_app.uploaded_path(uploaded)))

        with patch.object(face_app.stripe.checkout.Session, 'retrieve', return_value=paid), \
             patch.object(face_app, 'analyze_face_with_ai', return_value=report):
            done = self.client.get('/api/success?session_id=cs_test_1').get_json()
        self.assertEqual(done['page'], 'success')
        self.assertEqual(done['report_labels']['gift'], 'Darul tău')
        self.assertEqual(len(done['analysis']['features']), 10)
        self.assertFalse(os.path.exists(face_app.uploaded_path(uploaded)))

        for _ in range(2):
            pdf = self.client.post('/api/download-pdf', headers=self.headers)
            self.assertEqual(pdf.status_code, 200)
            self.assertTrue(pdf.data.startswith(b'%PDF'))

        deleted = self.client.post('/api/delete-report', headers=self.headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.post('/api/download-pdf', headers=self.headers).status_code, 404)

    def test_upload_returns_a_free_symmetry_preview(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(80 <= response.get_json()['preview']['symmetry_index'] <= 99)

    def test_checkout_speaks_the_customer_language(self):
        self.assertEqual(self.upload().status_code, 200)
        created = SimpleNamespace(id='cs_test_2', url='https://checkout.stripe.test/x')
        with patch.object(face_app.stripe.checkout.Session, 'create', return_value=created) as create:
            response = self.client.post('/api/create-checkout-session', headers={**self.headers, 'Accept': 'application/json'})
        self.assertEqual(response.get_json()['checkout_url'], created.url)
        kwargs = create.call_args.kwargs
        self.assertEqual(kwargs['locale'], 'ro')
        self.assertIn('Harta chipului', kwargs['line_items'][0]['price_data']['product_data']['name'])
        self.assertEqual(kwargs['line_items'][0]['price_data']['unit_amount'], 2999)

    def test_share_card_needs_a_report_and_contains_no_photo(self):
        self.assertEqual(self.client.get('/api/share-card').status_code, 404)
        report = openai_service.normalize_report(sample_raw(), {'symmetry_index': 91})
        self.assertEqual(self.upload().status_code, 200)
        with self.client.session_transaction() as session:
            session['free_analysis'] = True
            session['free_analysis_expires_at'] = 9999999999
        with patch.object(face_app, 'analyze_face_with_ai', return_value=report):
            self.assertEqual(self.client.post('/api/free-analysis', headers=self.headers).status_code, 200)
        card = self.client.get('/api/share-card')
        self.assertEqual(card.status_code, 200)
        self.assertTrue(card.data.startswith(b'\x89PNG'))

    def test_failed_free_analysis_gives_the_code_back(self):
        self.assertEqual(self.upload().status_code, 200)
        with self.client.session_transaction() as session:
            session['free_analysis'] = True
            session['free_analysis_expires_at'] = 9999999999
        with patch.object(face_app, 'analyze_face_with_ai', return_value={'error': 'Analysis failed', 'message': 'busy'}):
            response = self.client.post('/api/free-analysis', headers=self.headers)
        self.assertEqual(response.status_code, 500)
        self.assertTrue(response.get_json()['retry'])
        with self.client.session_transaction() as session:
            self.assertTrue(session['free_analysis'])

    def test_refresh_while_the_report_is_written_waits_instead_of_paying_twice(self):
        import threading, time as _time
        self.assertEqual(self.upload().status_code, 200)
        with self.client.session_transaction() as session:
            session['stripe_session_id'] = 'cs_test_3'
            uploaded = session['uploaded_file']
        base = face_app.uploaded_path(uploaded)
        # Another request is already writing this report.
        face_app._write_marker(base + '.lock', str(int(_time.time())))
        report = openai_service.normalize_report(sample_raw(), {'symmetry_index': 91})
        report_id = 'analysis_concurrent.pdf'
        with open(face_app.analysis_path(report_id), 'w', encoding='utf-8') as handle:
            json.dump(report, handle, ensure_ascii=False)

        def finish():
            _time.sleep(1)
            face_app._write_marker(base + '.report', report_id)
        threading.Thread(target=finish).start()
        paid = SimpleNamespace(payment_status='paid')
        with patch.object(face_app.stripe.checkout.Session, 'retrieve', return_value=paid), \
             patch.object(face_app, 'analyze_face_with_ai') as ai:
            page = self.client.get('/api/success?session_id=cs_test_3').get_json()
        ai.assert_not_called()
        self.assertEqual(page['page'], 'success')
        face_app.safe_remove(base + '.lock')
        face_app.safe_remove(base + '.report')


if __name__ == '__main__':
    unittest.main()
