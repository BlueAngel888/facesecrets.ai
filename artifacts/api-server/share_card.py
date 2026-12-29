"""A shareable story image (1080x1920) for TikTok, Instagram and WhatsApp.

It carries the archetype, the face element and the symmetry index, never
the photo, so sharing it reveals nothing private.
"""
import io
import math
import os

from PIL import Image, ImageDraw, ImageFont

from report_i18n import labels

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
NIGHT = (21, 18, 15)
GOLD = (168, 131, 75)
GOLD_SOFT = (217, 195, 154)
PAPER = (255, 253, 249)
W, H = 1080, 1920


def _font(language, role, size):
    if language == 'zh':
        name = 'NotoSansSC-Regular.ttf'
    elif language == 'ja':
        name = 'NotoSansJP-Regular.ttf'
    elif language == 'ar':
        name = 'NotoNaskhArabic-Bold.ttf' if role == 'head' else 'NotoNaskhArabic-Regular.ttf'
    else:
        name = {'head': 'PlayfairDisplay-Regular.ttf', 'italic': 'PlayfairDisplay-Italic.ttf',
                'body': 'SourceSans3-SemiBold.ttf'}[role]
    # Basic layout everywhere: Arabic is shaped by arabic_reshaper and
    # python-bidi, so the result does not depend on libraqm being installed.
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size, layout_engine=ImageFont.Layout.BASIC)


def _shape(text, language):
    if language != 'ar':
        return text
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))


def _wrap(draw, text, font, width, language):
    """Greedy wrap; CJK text wraps per character."""
    units = list(text) if language in ('zh', 'ja') else text.split()
    joiner = '' if language in ('zh', 'ja') else ' '
    lines, current = [], ''
    for unit in units:
        candidate = f'{current}{joiner}{unit}' if current else unit
        if current and draw.textlength(_shape(candidate, language), font=font) > width:
            lines.append(current)
            current = unit
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def render_share_card(report, language='en'):
    """Return PNG bytes for the report's share card."""
    L = labels(language)
    image = Image.new('RGB', (W, H), NIGHT)
    draw = ImageDraw.Draw(image)
    draw.rectangle((40, 40, W - 40, H - 40), outline=GOLD, width=2)

    cx, cy = W // 2, 700
    for r in (130, 200, 270, 340):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(110, 88, 56), width=2)
    for dy in (-180, -60, 60, 180):
        half = int(math.sqrt(max(0, 340 ** 2 - dy ** 2)))
        draw.line((cx - half, cy + dy, cx + half, cy + dy), fill=(90, 72, 46), width=1)
    draw.line((cx, cy - 340, cx, cy + 340), fill=(90, 72, 46), width=1)
    if not (report.get("symmetry") or {}).get("index"):
        draw.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=GOLD)

    def centered(text, font, y, color):
        text = _shape(text, language)
        draw.text((W / 2, y), text, font=font, fill=color, anchor='mm')

    kicker = L['archetype'] if language in ('zh', 'ja', 'ar') else ' '.join(L['archetype'].upper())
    centered(kicker, _font(language, 'body', 34), 170, GOLD)
    archetype = (report.get('archetype') or {}).get('name') or L['cover_title']
    title_font = _font(language, 'italic', 96)
    lines = _wrap(draw, archetype, title_font, W - 200, language)[:3]
    y = 300 - (len(lines) - 1) * 55
    for line in lines:
        centered(line, title_font, y, PAPER)
        y += 112

    index = (report.get('symmetry') or {}).get('index')
    if index:
        centered(str(index), _font(language, 'head', 210), cy, GOLD_SOFT)
        centered(L['symmetry_index'], _font(language, 'body', 34), cy + 150, GOLD)

    element = (report.get('face_shape') or {}).get('element')
    y = 1180
    if element:
        centered(L['element'], _font(language, 'body', 32), y, GOLD)
        centered(element, _font(language, 'head', 64), y + 70, PAPER)
        y += 200

    features = report.get('features') or []
    affirmation = next((f.get('affirmation') for f in features if f.get('affirmation')), '')
    if affirmation:
        quote_font = _font(language, 'italic', 50)
        for line in _wrap(draw, affirmation, quote_font, W - 240, language)[:4]:
            centered(line, quote_font, y, GOLD_SOFT)
            y += 66

    centered('facesecrets.ai', _font(language, 'body', 44), H - 150, PAPER)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()
