"""The premium PDF report.

Design: a dark cover with gold lines, then cream pages set in Playfair Display
(headings) and Source Sans 3 (text). Chinese, Japanese and Arabic reports use
Noto fonts; Arabic is shaped and laid out right to left. Every label comes from
report_i18n so the whole report reads in the customer's language.
"""
import logging
import math
import os
from datetime import date
from html import escape

from reportlab.graphics.shapes import Drawing, Rect, Line, String, Circle
from reportlab.lib.colors import HexColor, Color
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether,
                                NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

from report_i18n import labels

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')

INK = HexColor('#1F1B17')
MUTED = HexColor('#6F655B')
GOLD = HexColor('#A8834B')
GOLD_SOFT = HexColor('#D9C39A')
CREAM = HexColor('#FAF6EF')
PAPER = HexColor('#FFFDF9')
NIGHT = HexColor('#15120F')
GIFT_BG = HexColor('#EEF1E6')
CHALLENGE_BG = HexColor('#F6EAE4')
STEP_BG = HexColor('#E9EEF1')
LINE = HexColor('#E6DCCB')

PAGE_W, PAGE_H = A4
MARGIN_X = 22 * mm
FRAME_W = PAGE_W - 2 * MARGIN_X

_registered = set()


def _register(name, filename):
    if name not in _registered:
        pdfmetrics.registerFont(TTFont(name, os.path.join(FONT_DIR, filename)))
        _registered.add(name)


def _fonts(language):
    """Return the font names for headings and text in this language."""
    if language == 'zh':
        _register('NotoSC', 'NotoSansSC-Regular.ttf')
        return dict(head='NotoSC', head_italic='NotoSC', body='NotoSC', bold='NotoSC', italic='NotoSC')
    if language == 'ja':
        _register('NotoJP', 'NotoSansJP-Regular.ttf')
        return dict(head='NotoJP', head_italic='NotoJP', body='NotoJP', bold='NotoJP', italic='NotoJP')
    if language == 'ar':
        _register('Naskh', 'NotoNaskhArabic-Regular.ttf')
        _register('Naskh-Bold', 'NotoNaskhArabic-Bold.ttf')
        return dict(head='Naskh-Bold', head_italic='Naskh', body='Naskh', bold='Naskh-Bold', italic='Naskh')
    for name, filename in (('Playfair', 'PlayfairDisplay-Regular.ttf'), ('Playfair-SemiBold', 'PlayfairDisplay-SemiBold.ttf'),
                           ('Playfair-Italic', 'PlayfairDisplay-Italic.ttf'), ('SourceSans', 'SourceSans3-Regular.ttf'),
                           ('SourceSans-SemiBold', 'SourceSans3-SemiBold.ttf'), ('SourceSans-Italic', 'SourceSans3-Italic.ttf')):
        _register(name, filename)
    return dict(head='Playfair-SemiBold', head_italic='Playfair-Italic', body='SourceSans',
                bold='SourceSans-SemiBold', italic='SourceSans-Italic')


# ---------------------------------------------------------------- text helpers

def _clean(value):
    if value is None:
        return ''
    if isinstance(value, dict):
        return ' '.join(_clean(v) for v in value.values() if v)
    if isinstance(value, list):
        return ' '.join(_clean(v) for v in value if v)
    return str(value).strip()


class RTLText(Flowable):
    """Right-to-left text: wraps in logical order, then shapes each line."""

    def __init__(self, text, style):
        super().__init__()
        self.text = text
        self.style = style
        self.lines = []

    def wrap(self, avail_width, avail_height):
        import arabic_reshaper
        from bidi.algorithm import get_display
        self._shape = lambda s: get_display(arabic_reshaper.reshape(s))
        width = avail_width - self.style.leftIndent - self.style.rightIndent
        self.lines = []
        for paragraph in self.text.split('\n'):
            current = ''
            for word in paragraph.split():
                candidate = f'{current} {word}'.strip()
                if current and pdfmetrics.stringWidth(self._shape(candidate), self.style.fontName, self.style.fontSize) > width:
                    self.lines.append(current)
                    current = word
                else:
                    current = candidate
            if current:
                self.lines.append(current)
        self.width = avail_width
        self.height = len(self.lines) * self.style.leading
        return avail_width, self.height

    def draw(self):
        canvas = self.canv
        canvas.setFont(self.style.fontName, self.style.fontSize)
        canvas.setFillColor(self.style.textColor)
        y = self.height - self.style.fontSize
        for line in self.lines:
            shaped = self._shape(line)
            if self.style.alignment == TA_CENTER:
                canvas.drawCentredString(self.width / 2, y, shaped)
            else:
                canvas.drawRightString(self.width - self.style.rightIndent, y, shaped)
            y -= self.style.leading

    def getSpaceBefore(self):
        return self.style.spaceBefore

    def getSpaceAfter(self):
        return self.style.spaceAfter


class Report:
    def __init__(self, language):
        self.language = language
        self.rtl = language == 'ar'
        self.cjk = language in ('zh', 'ja')
        self.f = _fonts(language)
        self.L = labels(language)
        align = TA_RIGHT if self.rtl else TA_LEFT
        wrap = 'CJK' if self.cjk else None
        lead = 1.55 if (self.cjk or self.rtl) else 1.45

        def style(name, font, size, color=INK, **kw):
            kw.setdefault('alignment', align)
            kw.setdefault('leading', size * lead)
            if wrap:
                kw.setdefault('wordWrap', wrap)
            return ParagraphStyle(name, fontName=font, fontSize=size, textColor=color, **kw)

        f = self.f
        self.s = {
            'h1': style('h1', f['head'], 25, INK, spaceAfter=4, leading=31),
            'kicker': style('kicker', f['bold'], 8.5, GOLD, spaceAfter=6, leading=12),
            'h2': style('h2', f['head'], 17, INK, spaceBefore=4, spaceAfter=6, leading=22),
            'h3': style('h3', f['bold'], 11.5, INK, spaceBefore=6, spaceAfter=3),
            'body': style('body', f['body'], 10.6, INK, spaceAfter=7),
            'lead': style('lead', f['head_italic'], 13.5, INK, spaceAfter=10, leading=20),
            'small': style('small', f['body'], 8.8, MUTED, spaceAfter=4),
            'obs': style('obs', f['italic'], 10, MUTED, spaceAfter=8),
            'label': style('label', f['bold'], 8.2, GOLD, spaceAfter=2, leading=11),
            'card': style('card', f['body'], 9.8, INK, spaceAfter=0),
            'quote': style('quote', f['head_italic'], 13, GOLD, alignment=TA_CENTER, spaceBefore=4, spaceAfter=4, leading=19),
            'big_quote': style('big_quote', f['head_italic'], 16, INK, alignment=TA_CENTER, leading=25),
            'center_small': style('center_small', f['body'], 9, MUTED, alignment=TA_CENTER),
            'toc': style('toc', f['body'], 11.5, INK, spaceAfter=5),
            'number': style('number', f['head'], 30, GOLD_SOFT, leading=32),
        }

    def quoted(self, text):
        marks = {'ro': ('„', '”'), 'de': ('„', '“'), 'fr': ('« ', ' »'), 'it': ('«', '»'), 'es': ('«', '»'),
                 'zh': ('“', '”'), 'ja': ('「', '」'), 'ar': ('«', '»')}
        start, end = marks.get(self.language, ('“', '”'))
        return f'{start}{_clean(text)}{end}'

    # A paragraph that works in every script.
    def p(self, text, style='body'):
        text = _clean(text)
        if not text:
            return None
        st = self.s[style] if isinstance(style, str) else style
        if self.rtl:
            return RTLText(text, st)
        return Paragraph(escape(text).replace('\n', '<br/>'), st)

    def add(self, story, text, style='body'):
        flowable = self.p(text, style)
        if flowable is not None:
            story.append(flowable)

    def section(self, story, number, title, kicker=None):
        story.append(CondPageBreak(70 * mm))
        story.append(Spacer(1, 4 * mm))
        if kicker or number:
            self.add(story, kicker or f'{number:02d}', 'kicker')
        self.add(story, title, 'h1')
        story.append(GoldRule(self.rtl))
        story.append(Spacer(1, 4 * mm))


class GoldRule(Flowable):
    def __init__(self, rtl=False, width=28 * mm):
        super().__init__()
        self.rtl = rtl
        self.rule_width = width

    def wrap(self, avail_width, avail_height):
        self.avail = avail_width
        return avail_width, 3

    def draw(self):
        self.canv.setStrokeColor(GOLD)
        self.canv.setLineWidth(1.2)
        x = self.avail - self.rule_width if self.rtl else 0
        self.canv.line(x, 1, x + self.rule_width, 1)


def _symmetry_gauge(index, fonts, L, rtl):
    width, height = FRAME_W, 26 * mm
    d = Drawing(width, height)
    bar_y, bar_h = 9 * mm, 3 * mm
    x0, x1 = 0, width
    scale = lambda v: x0 + (x1 - x0) * (v - 50) / 50.0
    d.add(Rect(x0, bar_y, x1 - x0, bar_h, fillColor=LINE, strokeColor=None))
    d.add(Rect(scale(85), bar_y, scale(95) - scale(85), bar_h, fillColor=GOLD_SOFT, strokeColor=None))
    marker = scale(max(50, min(100, index)))
    d.add(Line(marker, bar_y - 2 * mm, marker, bar_y + bar_h + 2 * mm, strokeColor=INK, strokeWidth=1.6))
    d.add(Circle(marker, bar_y + bar_h + 3.2 * mm, 1.3 * mm, fillColor=GOLD, strokeColor=None))
    for v in (50, 60, 70, 80, 90, 100):
        d.add(String(scale(v), bar_y - 6 * mm, str(v), fontName=fonts['body'], fontSize=7.5,
                     fillColor=MUTED, textAnchor='middle' if 50 < v < 100 else ('start' if v == 50 else 'end')))
    return d


def _on_cover(report, data):
    L, f = report.L, report.f

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(NIGHT)
        canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
        canvas.setStrokeColor(GOLD)
        canvas.setLineWidth(0.6)
        inset = 11 * mm
        canvas.rect(inset, inset, PAGE_W - 2 * inset, PAGE_H - 2 * inset, stroke=1, fill=0)
        # A quiet face-map ornament: concentric rings crossed by the three
        # facial zones of classical face reading.
        cx, cy = PAGE_W / 2, PAGE_H * 0.60
        canvas.setStrokeColor(Color(GOLD.red, GOLD.green, GOLD.blue, alpha=0.55))
        for r in (22, 34, 46, 58):
            canvas.circle(cx, cy, r * mm, stroke=1, fill=0)
        canvas.setLineWidth(0.4)
        for dy in (-30, -10, 10, 30):
            half = math.sqrt(max(0, (58 * mm) ** 2 - (dy * mm) ** 2))
            canvas.line(cx - half, cy + dy * mm, cx + half, cy + dy * mm)
        canvas.line(cx, cy - 58 * mm, cx, cy + 58 * mm)
        canvas.setFillColor(GOLD)
        canvas.circle(cx, cy, 1.6 * mm, stroke=0, fill=1)

        def text(value, font, size, y, color):
            if not value:
                return
            if report.rtl:
                import arabic_reshaper
                from bidi.algorithm import get_display
                value = get_display(arabic_reshaper.reshape(value))
            canvas.setFont(font, size)
            canvas.setFillColor(color)
            canvas.drawCentredString(PAGE_W / 2, y, value)

        kicker = L['cover_kicker'] if report.cjk or report.rtl else ' '.join(L['cover_kicker'].upper())
        text(kicker, f['bold'], 9, PAGE_H - 42 * mm, GOLD)
        text(L['cover_title'], f['head'], 34, PAGE_H * 0.285, PAPER)
        # Subtitle, wrapped by hand on the cover.
        sub_style = ParagraphStyle('cover_sub', fontName=f['italic'], fontSize=11.5, leading=17,
                                   textColor=GOLD_SOFT, alignment=TA_CENTER,
                                   wordWrap='CJK' if report.cjk else None)
        if report.rtl:
            text(L['cover_sub'], f['italic'], 11.5, PAGE_H * 0.245, GOLD_SOFT)
        else:
            sub = Paragraph(escape(L['cover_sub']), sub_style)
            w, h = sub.wrap(120 * mm, 40 * mm)
            sub.drawOn(canvas, (PAGE_W - w) / 2, PAGE_H * 0.255 - h)
        archetype = _clean((data.get('archetype') or {}).get('name'))
        if archetype:
            text(L["archetype"], f["body"], 9.5, PAGE_H * 0.17, GOLD_SOFT)
            text(archetype, f['head_italic'], 19, PAGE_H * 0.17 - 9 * mm, PAPER)
        text(f"{L['prepared']} {date.today().strftime('%d.%m.%Y')}  ·  facesecrets.ai", f['body'], 8.5, 20 * mm, GOLD_SOFT)
        canvas.restoreState()
    return draw


def _on_page(report):
    L, f = report.L, report.f

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(CREAM)
        canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN_X, 16 * mm, PAGE_W - MARGIN_X, 16 * mm)
        canvas.line(MARGIN_X, PAGE_H - 15 * mm, PAGE_W - MARGIN_X, PAGE_H - 15 * mm)
        canvas.setFont(f['bold'], 7.5)
        canvas.setFillColor(GOLD)
        brand = 'FACESECRETS'
        footer = L['private']
        if report.rtl:
            import arabic_reshaper
            from bidi.algorithm import get_display
            footer = get_display(arabic_reshaper.reshape(footer))
        canvas.drawString(MARGIN_X, PAGE_H - 12.5 * mm, brand)
        canvas.setFont(f['body'], 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN_X, 11.5 * mm, footer)
        canvas.drawRightString(PAGE_W - MARGIN_X, 11.5 * mm, str(doc.page))
        canvas.restoreState()
    return draw


def _card(report, label, text, background, width):
    content = [p for p in (report.p(label, 'label'), report.p(text, 'card')) if p is not None]
    table = Table([[content]], colWidths=[width])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), background),
        ('LEFTPADDING', (0, 0), (-1, -1), 9), ('RIGHTPADDING', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    return table


def _feature(report, index, feature):
    L = report.L
    story = [CondPageBreak(80 * mm), Spacer(1, 3 * mm)]
    conf = L.get(f"conf_{feature.get('confidence', 'medium')}", '')
    head_cells = [report.p(f'{index:02d}', 'number'), report.p(feature.get('name'), 'h2'),
                  report.p(f"{L['confidence']}: {conf}" if conf else '', 'small')]
    head = Table([head_cells[::-1] if report.rtl else head_cells],
                 colWidths=[18 * mm, FRAME_W - 68 * mm, 50 * mm][::-1] if report.rtl else [18 * mm, FRAME_W - 68 * mm, 50 * mm])
    head.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                              ('RIGHTPADDING', (0, 0), (-1, -1), 0), ('LINEBELOW', (0, 0), (-1, -1), 0.5, LINE),
                              ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))
    story.append(head)
    story.append(Spacer(1, 3 * mm))
    if feature.get('observation'):
        story.append(report.p(f"{L['observed']}: {feature['observation']}", 'obs'))
    report.add(story, feature.get('meaning'))
    lenses = [l for l in feature.get('lenses') or [] if l.get('insight')]
    if lenses:
        rows = []
        for lens in lenses:
            cells = [report.p(lens.get('tradition'), 'label'), report.p(lens.get('insight'), 'small')]
            rows.append(cells[::-1] if report.rtl else cells)
        widths = [36 * mm, FRAME_W - 36 * mm]
        table = Table(rows, colWidths=widths[::-1] if report.rtl else widths)
        table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                                   ('RIGHTPADDING', (0, 0), (-1, -1), 6), ('TOPPADDING', (0, 0), (-1, -1), 2),
                                   ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
        story.append(Spacer(1, 1 * mm))
        story.append(report.p(L['lenses'], 'h3'))
        story.append(table)
    half = (FRAME_W - 4 * mm) / 2
    cards = []
    pair = [(L['gift'], feature.get('gift'), GIFT_BG), (L['challenge'], feature.get('challenge'), CHALLENGE_BG)]
    pair = [item for item in pair if item[1]]
    if pair:
        cells, styles = [], [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 9),
                             ('RIGHTPADDING', (0, 0), (-1, -1), 9), ('TOPPADDING', (0, 0), (-1, -1), 8),
                             ('BOTTOMPADDING', (0, 0), (-1, -1), 9)]
        for label, text, background in pair:
            cells.append([report.p(label, 'label'), report.p(text, 'card')])
        if len(cells) == 2:
            row = [cells[0], '', cells[1]]
            if report.rtl:
                row = row[::-1]
                pair = pair[::-1]
            widths = [half, 4 * mm, half]
            styles += [('BACKGROUND', (0, 0), (0, 0), pair[0][2]), ('BACKGROUND', (2, 0), (2, 0), pair[1][2]),
                       ('LEFTPADDING', (1, 0), (1, 0), 0), ('RIGHTPADDING', (1, 0), (1, 0), 0)]
        else:
            row, widths = cells, [FRAME_W]
            styles.append(('BACKGROUND', (0, 0), (0, 0), pair[0][2]))
        grid = Table([row], colWidths=widths)
        grid.setStyle(TableStyle(styles))
        cards += [Spacer(1, 3 * mm), grid]
    if feature.get('today_step'):
        cards += [Spacer(1, 2.5 * mm), _card(report, L['today_step'], feature['today_step'], STEP_BG, FRAME_W)]
    if feature.get('affirmation'):
        cards += [Spacer(1, 2 * mm), report.p(report.quoted(feature['affirmation']), 'quote')]
    if cards:
        story.append(KeepTogether(cards))
    story.append(Spacer(1, 6 * mm))
    return story


def _measurement_rows(report, m):
    L = report.L
    rows = []

    def add(label, value):
        if value is not None and value != '':
            rows.append([report.p(label, 'small'), report.p(value, 'body')])

    if m.get('eye_line_tilt_degrees') is not None:
        add(L['m_eye_tilt'], f"{m['eye_line_tilt_degrees']:+.1f}°")
    if m.get('mouth_line_vs_eye_line_degrees') is not None:
        add(L['m_mouth_tilt'], f"{m['mouth_line_vs_eye_line_degrees']:+.1f}°")
    if m.get('face_width_to_height'):
        add(L['m_proportion'], f"{m['face_width_to_height']:.2f}")
    if m.get('eye_distance_to_face_width'):
        add(L['m_eye_distance'], f"{m['eye_distance_to_face_width']:.2f}")
    if m.get('mouth_width_to_eye_distance'):
        add(L['m_mouth_width'], f"{m['mouth_width_to_eye_distance']:.2f}")
    if m.get('head_turn'):
        add(L['m_head_turn'], L.get(f"turn_{m['head_turn']}", m['head_turn']))
    return [r[::-1] if report.rtl else r for r in rows]


def _build_story(report, data):
    L = report.L
    story = [NextPageTemplate('page'), PageBreak()]
    number = 0

    # Letter and how to read.
    if data.get('letter'):
        number += 1
        report.section(story, number, L['letter'])
        for paragraph in str(data['letter']).split('\n'):
            report.add(story, paragraph, 'body')
        story.append(Spacer(1, 4 * mm))
        report.add(story, L['how_to_read'], 'obs')

    # Summary, photo quality and measurements.
    if data.get('executive_summary'):
        number += 1
        report.section(story, number, L['summary'])
        report.add(story, data['executive_summary'], 'lead')
        quality = data.get('image_quality') or {}
        if quality.get('notes'):
            conf = L.get(f"conf_{quality.get('confidence', 'medium')}", '')
            story.append(report.p(L['photo_quality'], 'h3'))
            report.add(story, f"{quality['notes']} ({L['confidence']}: {conf})", 'small')
        rows = _measurement_rows(report, data.get('measurements') or {})
        if rows:
            story.append(report.p(L['measurements'], 'h3'))
            widths = [70 * mm, FRAME_W - 70 * mm]
            table = Table(rows, colWidths=widths[::-1] if report.rtl else widths)
            table.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 0.4, LINE), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                       ('LEFTPADDING', (0, 0), (-1, -1), 0), ('TOPPADDING', (0, 0), (-1, -1), 3),
                                       ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
            story.append(table)

    # Archetype and face shape.
    archetype = data.get('archetype') or {}
    shape = data.get('face_shape') or {}
    if archetype.get('essence') or shape.get('meaning'):
        number += 1
        report.section(story, number, L['archetype'])
        if archetype.get('name'):
            report.add(story, archetype['name'], 'big_quote')
            story.append(Spacer(1, 3 * mm))
        report.add(story, archetype.get('essence'))
        if shape.get('meaning'):
            story.append(Spacer(1, 3 * mm))
            story.append(report.p(L['face_shape'], 'h2'))
            if shape.get('element'):
                report.add(story, f"{L['element']}: {shape['element']}", 'label')
            if shape.get('observation'):
                report.add(story, f"{L['observed']}: {shape['observation']}", 'obs')
            report.add(story, shape['meaning'])

    # Features.
    features = data.get('features') or []
    if features:
        number += 1
        story.append(PageBreak())
        report.section(story, number, L['features'])
        report.add(story, L['how_to_read'], 'obs')
        for index, feature in enumerate(features, 1):
            story += _feature(report, index, feature)

    # Symmetry.
    symmetry = data.get('symmetry') or {}
    if symmetry.get('reading') or symmetry.get('index'):
        number += 1
        report.section(story, number, L['symmetry'])
        if symmetry.get('index'):
            story.append(report.p(f"{L['symmetry_index']}: {symmetry['index']} / 100", 'h2'))
            story.append(_symmetry_gauge(int(symmetry['index']), report.f, L, report.rtl))
            report.add(story, L['symmetry_note'], 'small')
            story.append(Spacer(1, 3 * mm))
        report.add(story, symmetry.get('reading'))
        exercises = symmetry.get('exercises') or []
        if exercises:
            story.append(report.p(L['exercises'], 'h3'))
            for exercise in exercises:
                title = exercise.get('name', '')
                if exercise.get('duration'):
                    title = f"{title} · {exercise['duration']}"
                story.append(KeepTogether([_card(report, title, exercise.get('how'), STEP_BG, FRAME_W), Spacer(1, 2 * mm)]))

    # Micro-expressions and first impression.
    micro = data.get('micro_expressions') or {}
    first = data.get('first_impression') or {}
    if micro.get('meaning') or first.get('reading'):
        number += 1
        report.section(story, number, L['micro'])
        if micro.get('observation'):
            report.add(story, f"{L['observed']}: {micro['observation']}", 'obs')
        report.add(story, micro.get('meaning'))
        if micro.get('practice'):
            story.append(_card(report, L['practice'], micro['practice'], STEP_BG, FRAME_W))
            story.append(Spacer(1, 4 * mm))
        if first.get('reading'):
            story.append(report.p(L['first_impression'], 'h2'))
            report.add(story, first['reading'])
            if first.get('tip'):
                story.append(_card(report, L['tip'], first['tip'], GIFT_BG, FRAME_W))

    # Life areas.
    areas = data.get('life_areas') or []
    if areas:
        number += 1
        story.append(PageBreak())
        report.section(story, number, L['life_areas'])
        for area in areas:
            block = [p for p in (report.p(area.get('title'), 'h2'), report.p(area.get('insight'))) if p is not None]
            for practice in area.get('practices') or []:
                block.append(report.p(f'•  {practice}' if not report.rtl else f'{practice}  •', 'card'))
                block.append(Spacer(1, 1.2 * mm))
            block.append(Spacer(1, 4 * mm))
            story.append(KeepTogether(block))

    # 7-day plan.
    plan = data.get('plan_7_days') or []
    if plan:
        number += 1
        report.section(story, number, L['plan'])
        rows = []
        for day in plan:
            cells = [report.p(f"{L['day']} {day.get('day')}" if report.language not in ('zh', 'ja') else
                              (f"第{day.get('day')}天" if report.language == 'zh' else f"{day.get('day')}{L['day']}"), 'label'),
                     report.p(day.get('focus'), 'h3'), report.p(day.get('action'), 'card')]
            rows.append(cells[::-1] if report.rtl else cells)
        widths = [22 * mm, 42 * mm, FRAME_W - 64 * mm]
        table = Table(rows, colWidths=widths[::-1] if report.rtl else widths)
        table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 0.4, LINE),
                                   ('ROWBACKGROUNDS', (0, 0), (-1, -1), [PAPER, CREAM]),
                                   ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                                   ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5)]))
        story.append(table)

    # Closing and limitations.
    if data.get('closing_message'):
        story.append(CondPageBreak(90 * mm))
        story.append(Spacer(1, 12 * mm))
        report.add(story, L['closing'], 'kicker' if report.rtl else 'kicker')
        report.add(story, data['closing_message'], 'big_quote')
        story.append(Spacer(1, 10 * mm))

    disclaimer = data.get('disclaimer') or ''
    story.append(CondPageBreak(40 * mm))
    story.append(report.p(L['limitations'], 'h3'))
    report.add(story, disclaimer, 'small')
    report.add(story, ('Traditional face-reading systems are cultural and historical frameworks, not scientific methods. '
                       'This report is for self-reflection and entertainment and is not medical, psychological or financial advice.')
               if report.language == 'en' or not disclaimer else '', 'small')
    return [f for f in story if f is not None]


def _legacy_to_v2(data):
    """Render answers from the first report format (no schema_version)."""
    if data.get('schema_version'):
        return data
    converted = dict(data)
    features = []
    for key, value in (data.get('analiza_trasaturi') or {}).items():
        if value:
            features.append({'key': key, 'name': key.replace('_', ' ').title(), 'meaning': _clean(value),
                             'confidence': 'medium'})
    converted['features'] = features
    areas = [{'key': k, 'title': k.replace('_', ' ').title(), 'insight': _clean(v), 'practices': []}
             for k, v in (data.get('recomandari_dezvoltare') or {}).items() if v]
    converted['life_areas'] = areas
    converted['plan_7_days'] = [{'day': i, 'focus': '', 'action': _clean(t)} for i, t in
                                enumerate(data.get('tips_long_term') or [], 1) if t]
    return converted


def generate_analysis_pdf(analysis_data, output_path, language='en'):
    """Write the report PDF for analysis_data to output_path."""
    try:
        report = Report(language)
        data = _legacy_to_v2(analysis_data or {})
        doc = BaseDocTemplate(output_path, pagesize=A4, title=report.L['cover_title'], author='FaceSecrets',
                              subject=report.L['cover_kicker'], creator='facesecrets.ai',
                              leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=22 * mm, bottomMargin=22 * mm)
        cover_frame = Frame(0, 0, PAGE_W, PAGE_H, id='cover', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        page_frame = Frame(MARGIN_X, 22 * mm, FRAME_W, PAGE_H - 44 * mm, id='page', leftPadding=0, rightPadding=0,
                           topPadding=0, bottomPadding=0)
        doc.addPageTemplates([
            PageTemplate(id='cover', frames=[cover_frame], onPage=_on_cover(report, data)),
            PageTemplate(id='page', frames=[page_frame], onPage=_on_page(report)),
        ])
        if 'error' in data:
            story = [NextPageTemplate('page'), PageBreak(), report.p(data.get('message', ''), 'body')]
        else:
            story = _build_story(report, data)
        doc.build([Spacer(1, 1)] + story)
        logging.info(f"PDF generated successfully: {output_path}")
    except Exception as e:
        logging.error(f"PDF generation error: {e}")
        raise
