import json
import os

from google import genai
from google.genai import types

DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
REQUIRED_KEYS = [
    "name", "count", "length", "width", "depth",
    "plain_length", "plain_width", "bars_per_m", "layers",
]

SCHEDULE_PROMPT = """هذا مخطط إنشائي يحتوي على جدول القواعد.
استخرج جميع نماذج القواعد وأرجع JSON فقط بصيغة قائمة بهذه المفاتيح:
name, count, length, width, depth, plain_length, plain_width, bars_per_m, layers
- اكتب name كما يظهر في المخطط.
- المقاسات بالمتر.
- إذا لم تجد plain_length أو plain_width أضف 0.20 على المسلحة.
- إذا لم يُذكر count ضع 0."""

FULL_DRAWING_PROMPT = """هذا مخطط إنشائي فيه لوحة القواعد وجدولها.
استخرج المقاسات من الجدول وعدّ مرات ظهور كل نموذج في اللوحة.
أرجع JSON فقط بصيغة قائمة بهذه المفاتيح:
name, count, length, width, depth, plain_length, plain_width, bars_per_m, layers
- اكتب name كما يظهر في المخطط.
- المقاسات بالمتر.
- إذا لم تجد plain_length أو plain_width أضف 0.20 على المسلحة."""


def _parse_json_list(raw_text):
    text = (raw_text or "").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end <= start:
            raise ValueError("لم يرجع النموذج JSON صالح.")
        data = json.loads(text[start : end + 1])

    if not isinstance(data, list):
        raise ValueError("البيانات المستخرجة ليست قائمة.")

    cleaned = []
    for row in data:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        item = {"name": name}
        for key in REQUIRED_KEYS[1:]:
            try:
                item[key] = float(row.get(key) or 0)
            except (TypeError, ValueError):
                item[key] = 0.0
        cleaned.append(item)

    if not cleaned:
        raise ValueError("لم يتم العثور على قواعد.")
    return cleaned


def _call_gemini(file_bytes, media_type, prompt, api_key=None, model=None):
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise ValueError("أضف GEMINI_API_KEY في متغير البيئة أو القائمة الجانبية.")

    client = genai.Client(api_key=key)
    response = client.models.generate_content(
        model=model or DEFAULT_MODEL,
        contents=[
            types.Part.from_bytes(data=file_bytes, mime_type=media_type),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0,
        ),
    )
    return _parse_json_list(response.text)


def read_schedule(file_bytes, media_type, api_key=None, model=None):
    return _call_gemini(file_bytes, media_type, SCHEDULE_PROMPT, api_key, model)


def read_drawing(file_bytes, media_type, api_key=None, model=None):
    return _call_gemini(file_bytes, media_type, FULL_DRAWING_PROMPT, api_key, model)
