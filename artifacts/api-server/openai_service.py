import base64
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor

from openai import OpenAI

logging.basicConfig(level=logging.INFO)

REPORT_SCHEMA_VERSION = 2

LANGUAGE_NAMES = {
    'en': 'English', 'ro': 'Romanian', 'de': 'German', 'it': 'Italian', 'fr': 'French',
    'es': 'Spanish', 'zh': 'Simplified Chinese', 'ar': 'Arabic', 'ja': 'Japanese',
}

# Feature keys in report order, split over two parallel requests so each
# answer stays well inside the output limit and the report arrives faster.
FEATURE_GROUPS = (
    ('forehead', 'eyebrows', 'eyes', 'nose', 'cheekbones'),
    ('mouth_lips', 'chin_jaw', 'ears', 'skin', 'expression_lines'),
)
FEATURE_KEYS = FEATURE_GROUPS[0] + FEATURE_GROUPS[1]
FEATURE_HINTS = {
    'forehead': 'forehead and hairline; traditionally the "sky" of the face, linked to vision, planning and thinking style',
    'eyebrows': 'eyebrows and the space between them (Yin Tang); traditionally linked to temperament, patience and drive',
    'eyes': 'eyes and eyelids; traditionally the "mirror of the soul", linked to attention, intuition and how one meets others',
    'nose': 'nose; traditionally the central "mountain" and Mian Xiang "Palace of Wealth", read as how one builds and keeps resources, time and energy',
    'cheekbones': 'cheekbones and mid-face; traditionally linked to presence, resilience and how one takes the lead',
    'mouth_lips': 'mouth and lips; traditionally linked to communication, warmth and how one expresses needs',
    'chin_jaw': 'chin and jawline; traditionally linked to perseverance, follow-through and steadiness',
    'ears': 'ears (say plainly if hair or angle hides them); traditionally linked to listening and learning',
    'skin': 'skin texture and tone as visible in this photo (never diagnose or comment on health); traditionally read as the current "season" and energy',
    'expression_lines': 'expression lines and habitual muscle patterns (smile lines, forehead lines); read as the expressions a person uses most',
}
LIFE_AREAS = ('emotional', 'cognitive', 'social', 'career_finances', 'vitality_habits', 'spiritual', 'holistic')

STYLE_EXAMPLE_RO = {
    'meaning': 'Fruntea ta este înaltă și deschisă, iar asta îi dă chipului tău aerul unui om care gândește în perspectivă. În toate tradițiile vechi, de la grecii lui Aristotel până la maeștrii chinezi ai Mian Xiang, fruntea este „cerul” chipului: locul viziunii, al planurilor și al felului în care te raportezi la propriul viitor. La tine, cerul acesta e senin și larg. Mintea ta are spațiu: vezi legături pe care alții le ratează.',
    'gift': 'Viziunea. Poți vedea unde vrei să ajungi înainte ca drumul să existe. Folosește-o: scrie-ți obiectivele mari pe hârtie, pentru că mintea ta lucrează cel mai bine când are o direcție clară.',
    'challenge': 'O minte care vede atât de departe poate rămâne prea mult timp în plan. Ideile bune stau uneori luni întregi „în sertar”, așteptând momentul perfect.',
    'today_step': 'Alege azi o idee la care te gândești de mult și fă primul pas, oricât de mic: un mesaj, o căutare sau o listă cu trei pași concreți.',
    'affirmation': 'Mintea mea vede drumul, iar pașii mei îl construiesc, unul câte unul.',
}

RULES = """
VOICE AND TONE
- Speak directly to the reader ("you", or "tu" in Romanian), warm, encouraging and empowering, like a
  wise friend who believes in them. Use gentle NLP-style reframing: every challenge is a growth space.
- Be descriptive, never a list of adjectives: explain WHAT is visible, WHAT the traditions say it means,
  and HOW the reader can use it in daily life. Plain language a teenager would understand.
- Be honest: every feature gets a real challenge, not flattery. Be specific to THIS face; never generic.
- Use short sentences. No em dashes. Avoid gendered adjectives when the language allows it.

SAFETY (non-negotiable)
- Separate what is visible in the photo from cultural interpretation. Traditional face reading is a
  cultural, historical framework, not science: phrase readings as "tradition says / is read as", never
  as facts about the person.
- Never infer or mention ethnicity, religion, sexuality, health conditions, mental health, intelligence
  scores, attractiveness ratings, age guesses, wealth, or future events. Do not diagnose skin or health.
- No predictions or guarantees. Practical steps must be safe, simple, free, and doable today.
- If something is hidden or unclear in the photo (hair, glasses, angle, lighting), say so and lower
  the confidence instead of guessing.
"""


def get_ai_client():
    """Create a fresh client using configured OpenAI credentials."""
    api_key = os.environ.get("AI_INTEGRATIONS_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY")
    base_url = os.environ.get("AI_INTEGRATIONS_OPENAI_BASE_URL")
    if not api_key:
        raise RuntimeError("OpenAI is not enabled for this app")
    return OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)


def encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


def _header(language, measurements):
    name = LANGUAGE_NAMES.get(language, 'English')
    example = ''
    if language == 'ro':
        example = ('\nSTYLE EXAMPLE (match this depth and warmth, do not copy it):\n'
                   + json.dumps(STYLE_EXAMPLE_RO, ensure_ascii=False, indent=1) + '\n')
    return f"""You are FaceSecrets, a master of the world's face-reading traditions (Chinese Mian Xiang,
Greek physiognomy, Islamic Firasa, Indian Samudrika Shastra, Korean Gwansang, European morphopsychology)
and of modern facial-expression science (Ekman's FACS). You write a private, premium self-reflection
report about the face in the attached photo.

Write EVERY text value in {name}. JSON keys stay exactly as given, in English.
{RULES}
Local measurements of this photo (computed by the app, use them to stay concrete; a symmetry index in
the 85-95 range is typical, small differences are normal and human):
{json.dumps(measurements or {}, ensure_ascii=False)}
{example}"""


def _features_prompt(language, measurements, keys, with_quality):
    items = '\n'.join(f'- "{k}": {FEATURE_HINTS[k]}' for k in keys)
    quality = ''
    if with_quality:
        quality = '''  "image_quality": {"overall": "excellent|good|limited", "confidence": "high|medium|low",
    "notes": "one or two sentences on lighting, angle and anything hidden, and how it affects the reading"},
'''
    return _header(language, measurements) + f"""
TASK: read these facial zones, in this order:
{items}

Respond with valid JSON only:
{{
{quality}  "features": [
    {{
      "key": "<one of the keys above>",
      "name": "the zone's name in {LANGUAGE_NAMES.get(language, 'English')}",
      "observation": "2-3 precise sentences: only what is visible (shape, size, proportion, position)",
      "meaning": "a 90-130 word paragraph addressed to the reader: what the traditions see in this exact feature and what it can mean in their life",
      "lenses": [{{"tradition": "tradition name", "insight": "one sentence, qualified as that tradition's view"}}],
      "gift": "Your gift: 2 sentences naming the strength and how to use it",
      "challenge": "Your challenge: 1-2 honest sentences on its shadow side",
      "today_step": "one concrete action they can do today, in 1-2 sentences",
      "affirmation": "a short first-person affirmation",
      "confidence": "high|medium|low"
    }}
  ]
}}
Give 2-3 lenses per feature. Return exactly {len(keys)} features with keys {list(keys)}."""


def _holistic_prompt(language, measurements):
    areas = ', '.join(LIFE_AREAS)
    return _header(language, measurements) + f"""
TASK: write the whole-face part of the report.

Respond with valid JSON only:
{{
  "executive_summary": "3 sentences: the essence of this face's reading and the reader's main gift, plus the photo's confidence level",
  "letter": "a personal opening letter of 120-170 words: welcome the reader, explain the report is a mirror not a verdict, that it tells the truth (gifts and challenges), and invite curiosity. No name, start with a greeting.",
  "archetype": {{"name": "a 2-3 word evocative archetype name for this face (e.g. 'The Warm Observer')", "essence": "80-110 words: how the features combine into one picture, its gift and its growth edge"}},
  "face_shape": {{"observation": "visible shape and the three facial zones (upper, middle, lower) proportions", "element": "the Mian Xiang five-element face type (Wood, Fire, Earth, Metal, Water) or a blend", "meaning": "90-120 words on what the shape and zones are traditionally read as, practical and encouraging"}},
  "symmetry": {{"reading": "80-110 words: interpret the symmetry index and measured tilts warmly and honestly; small asymmetry is normal and often adds character; part of it comes from habits", "exercises": [{{"name": "exercise name", "how": "clear instructions in 2-3 sentences", "duration": "e.g. 2 minutes daily"}}]}},
  "micro_expressions": {{"observation": "the expression at the moment of the photo described with FACS action units (e.g. AU6+AU12), only what is visible", "meaning": "70-100 words on what this expression communicates to others, without mind reading", "practice": "one short practice to use their expression consciously"}},
  "first_impression": {{"reading": "60-90 words on the likely first impression this expression gives (warmth, competence, approachability) and why", "tip": "one practical tip for photos, interviews or meetings"}},
  "life_areas": [{{"key": "one of: {areas}", "title": "the area's name", "insight": "70-100 words connecting the face reading to this life area, encouraging and concrete", "practices": ["practice 1", "practice 2", "practice 3"]}}],
  "plan_7_days": [{{"day": 1, "focus": "theme of the day", "action": "one concrete action of 10-20 minutes"}}],
  "closing_message": "a 60-90 word closing that gives wings: what they already have, and the invitation to use it",
  "disclaimer": "2 sentences: traditional face reading is a cultural framework for self-reflection and entertainment, not science, diagnosis or prediction"
}}
Give exactly 7 life_areas (one per key: {areas}), 3-4 symmetry exercises (simple facial-muscle and habit exercises such as chewing on both sides or relaxing the jaw, nothing medical), and 7 days in the plan."""


def _call(client, prompt, base64_image, max_tokens):
    response = client.chat.completions.create(
        model=os.environ.get("REPLIT_AI_MODEL", os.environ.get("OPENAI_MODEL", "gpt-4o")),
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}", "detail": "high"}},
            ],
        }],
        response_format={"type": "json_object"},
        max_completion_tokens=max_tokens,
    )
    choice = response.choices[0]
    content = choice.message.content
    if not content:
        refusal = getattr(choice.message, 'refusal', None)
        raise ValueError(f"Empty AI answer ({refusal or choice.finish_reason})")
    if choice.finish_reason == 'length':
        raise ValueError("AI answer was cut off")
    return json.loads(content)


def _call_with_retry(client, prompt, base64_image, max_tokens, attempts=2):
    last_error = None
    for attempt in range(attempts):
        try:
            return _call(client, prompt, base64_image, max_tokens)
        except Exception as error:  # noqa: BLE001 - retried once, then surfaced
            last_error = error
            text = str(error).lower()
            logging.warning("AI request attempt %s failed: %s", attempt + 1, error)
            if 'insufficient_quota' in text or 'credit' in text or 'invalid_api_key' in text:
                break
    raise last_error


def _text(value, limit=2400):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        value = ' '.join(_text(v) for v in (value.values() if isinstance(value, dict) else value))
    return str(value).strip()[:limit]


def _confidence(value):
    value = _text(value).lower()
    return value if value in ('high', 'medium', 'low') else 'medium'


def normalize_report(raw, measurements=None):
    """Coerce the merged AI answers into the stable report shape (schema v2).

    Missing parts become empty values so the PDF and the web page never
    break on an incomplete answer. ``recomandari_dezvoltare`` and
    ``tips_long_term`` are kept for older mobile builds.
    """
    raw = raw if isinstance(raw, dict) else {}
    features = []
    by_key = {}
    for item in raw.get('features') or []:
        if isinstance(item, dict) and item.get('key') in FEATURE_KEYS and item['key'] not in by_key:
            by_key[item['key']] = item
    for key in FEATURE_KEYS:
        item = by_key.get(key)
        if not item:
            continue
        lenses = []
        for lens in item.get('lenses') or []:
            if isinstance(lens, dict) and _text(lens.get('insight')):
                lenses.append({'tradition': _text(lens.get('tradition'), 80), 'insight': _text(lens.get('insight'), 600)})
        features.append({
            'key': key,
            'name': _text(item.get('name'), 80) or key.replace('_', ' ').title(),
            'observation': _text(item.get('observation'), 900),
            'meaning': _text(item.get('meaning')),
            'lenses': lenses[:4],
            'gift': _text(item.get('gift'), 700),
            'challenge': _text(item.get('challenge'), 700),
            'today_step': _text(item.get('today_step'), 700),
            'affirmation': _text(item.get('affirmation'), 300),
            'confidence': _confidence(item.get('confidence')),
        })

    def section(name, fields):
        value = raw.get(name) if isinstance(raw.get(name), dict) else {}
        return {field: _text(value.get(field)) for field in fields}

    symmetry = section('symmetry', ('reading',))
    symmetry['exercises'] = [
        {'name': _text(e.get('name'), 120), 'how': _text(e.get('how'), 700), 'duration': _text(e.get('duration'), 80)}
        for e in (raw.get('symmetry') or {}).get('exercises') or [] if isinstance(e, dict) and _text(e.get('how'))
    ][:5] if isinstance(raw.get('symmetry'), dict) else []
    if measurements and measurements.get('symmetry_index') is not None:
        symmetry['index'] = int(measurements['symmetry_index'])

    life_areas = []
    seen = set()
    for area in raw.get('life_areas') or []:
        if not isinstance(area, dict) or not _text(area.get('insight')):
            continue
        key = area.get('key') if area.get('key') in LIFE_AREAS else None
        if key in seen:
            continue
        seen.add(key)
        life_areas.append({
            'key': key or 'holistic',
            'title': _text(area.get('title'), 80),
            'insight': _text(area.get('insight')),
            'practices': [_text(p, 400) for p in (area.get('practices') or []) if _text(p)][:4],
        })

    plan = []
    for index, day in enumerate(raw.get('plan_7_days') or [], 1):
        if isinstance(day, dict) and _text(day.get('action')):
            plan.append({'day': index, 'focus': _text(day.get('focus'), 120), 'action': _text(day.get('action'), 500)})
    plan = plan[:7]

    quality = raw.get('image_quality') if isinstance(raw.get('image_quality'), dict) else {}
    report = {
        'schema_version': REPORT_SCHEMA_VERSION,
        'image_quality': {
            'overall': _text(quality.get('overall'), 40),
            'confidence': _confidence(quality.get('confidence')),
            'notes': _text(quality.get('notes'), 600),
        },
        'measurements': measurements or {},
        'executive_summary': _text(raw.get('executive_summary'), 1200),
        'letter': _text(raw.get('letter'), 2000),
        'archetype': section('archetype', ('name', 'essence')),
        'face_shape': section('face_shape', ('observation', 'element', 'meaning')),
        'features': features,
        'symmetry': symmetry,
        'micro_expressions': section('micro_expressions', ('observation', 'meaning', 'practice')),
        'first_impression': section('first_impression', ('reading', 'tip')),
        'life_areas': life_areas,
        'plan_7_days': plan,
        'closing_message': _text(raw.get('closing_message'), 1200),
        'disclaimer': _text(raw.get('disclaimer'), 800),
    }
    # Older mobile builds render these two keys.
    report['recomandari_dezvoltare'] = {a['title'] or a['key']: a['insight'] for a in life_areas}
    report['tips_long_term'] = [f"{d['focus']}: {d['action']}" if d['focus'] else d['action'] for d in plan]
    return report


def report_is_complete(report):
    """A report is sellable when the core parts are present."""
    return bool(report.get('executive_summary')) and len(report.get('features') or []) >= 7


def analyze_face_with_ai(image_path, language='en', face_data=None):
    """Write the full report with three parallel AI requests.

    Returns the normalized report, or {'error', 'message'} on failure.
    """
    try:
        from face_metrics import ai_context
        measurements = ai_context(face_data) if face_data and 'symmetry_index' in face_data else (face_data or {})
        base64_image = encode_image(image_path)
        client = get_ai_client()
        prompts = [
            (_features_prompt(language, measurements, FEATURE_GROUPS[0], False), 6000),
            (_features_prompt(language, measurements, FEATURE_GROUPS[1], True), 6000),
            (_holistic_prompt(language, measurements), 8000),
        ]
        logging.info("Making %s parallel AI vision requests", len(prompts))
        with ThreadPoolExecutor(max_workers=len(prompts)) as pool:
            futures = [pool.submit(_call_with_retry, client, p, base64_image, t) for p, t in prompts]
            first, second, holistic = [f.result() for f in futures]

        merged = dict(holistic if isinstance(holistic, dict) else {})
        merged['features'] = list((first or {}).get('features') or []) + list((second or {}).get('features') or [])
        merged['image_quality'] = (second or {}).get('image_quality') or {}
        report = normalize_report(merged, measurements)
        if not report_is_complete(report):
            raise ValueError("The AI answer was incomplete")
        return report

    except Exception as e:
        logging.error(f"AI analysis error: {e}")
        error_text = str(e).lower()
        if "insufficient_quota" in error_text or "credit_balance_exhausted" in error_text or "no credits remaining" in error_text:
            message = "The AI analysis service has no OpenAI credits remaining. Please try again after billing is restored."
        elif "rate_limit" in error_text or "too many requests" in error_text:
            message = "The AI analysis service is busy. Please wait a moment and try again."
        else:
            message = "The analysis service is temporarily unavailable. Please try again in a moment; you will not be charged twice."
        return {
            "error": "Analysis failed",
            "message": message
        }


def translate_text(text, target_language):
    """
    Translate text to target language
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Translation text is required")
    if len(text) > 4000:
        raise ValueError("Translation text is too long")

    try:
        target_name = LANGUAGE_NAMES.get(target_language, 'English')
        response = get_ai_client().chat.completions.create(
            model=os.environ.get("REPLIT_AI_TRANSLATION_MODEL", "gpt-5.4-mini"),
            messages=[
                {
                    "role": "system",
                    "content": f"You are a professional translator. Translate the following text to {target_name}. Maintain the tone and meaning while adapting to cultural context."
                },
                {
                    "role": "user",
                    "content": text
                }
            ],
            max_completion_tokens=1500
        )

        return response.choices[0].message.content

    except Exception as e:
        logging.error(f"Translation error: {e}")
        return text  # Return original text if translation fails
