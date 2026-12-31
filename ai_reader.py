import json
import os

from google import genai
from google.genai import types

DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
REQUIRED_KEYS = [
    "name", "count", "length", "width", "depth",
    "plain_length", "plain_width", "bars_per_m", "layers",
]

SCHEDULE_PROMPT = """هذه صورة مقصوصة لجدول القواعد الإنشائية فقط.
استخرج جميع صفوف الجدول بدقة وأرجع JSON فقط بصيغة قائمة بهذه المفاتيح:
name, count, length, width, depth, plain_length, plain_width, bars_per_m, layers
- اكتب name تماماً كما يظهر في الجدول (مثل ق ١، ق ٢، ق م، ق ر).
- المقاسات بالمتر (مثلاً 180 سم = 1.8).
- إذا كُتب أن العادية برفرفة 10 سم، فاجعل plain_length = length + 0.20 و plain_width = width + 0.20.
- إذا لم يُذكر الطول/العرض (مثل "بالرسم") ضع 0.
- layers = 1 إذا كان التسليح سفلي فقط، و 2 إذا كان سفلي وعلوي.
- اجعل count = 0 دائماً."""

COUNT_PROMPT_TEMPLATE = """هذه صورة مقصوصة للوحة القواعد فقط.
عدّ مرات ظهور كل نموذج من النماذج التالية على اللوحة بدقة (لا تعدّ أسماء الأعمدة ع أو الشدادات ش):
{names}
أرجع JSON فقط بصيغة كائن (object) المفتاح فيه هو اسم القاعدة والقيمة هي العدد الصحيح."""

FULL_DRAWING_PROMPT = """هذا مخطط إنشائي فيه لوحة القواعد وجدولها.
استخرج المقاسات من الجدول وعدّ مرات ظهور كل نموذج في اللوحة.
أرجع JSON فقط بصيغة قائمة بهذه المفاتيح:
name, count, length, width, depth, plain_length, plain_width, bars_per_m, layers
- اكتب name كما يظهر في المخطط.
- المقاسات بالمتر.
- إذا لم تجد plain_length أو plain_width أضف 0.20 على المسلحة."""


def _extract_json(raw_text, open_char="[", close_char="]"):
    text = (raw_text or "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find(open_char), text.rfind(close_char)
        if start == -1 or end <= start:
            raise ValueError("لم يرجع النموذج JSON صالح.")
        return json.loads(text[start : end + 1])


def _call_gemini_raw(file_bytes, media_type, prompt, api_key=None, model=None):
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
    return response.text


def _clean_rows(data):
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


def read_schedule(file_bytes, media_type, api_key=None, model=None):
    raw = _call_gemini_raw(file_bytes, media_type, SCHEDULE_PROMPT, api_key, model)
    return _clean_rows(_extract_json(raw, "[", "]"))


def count_footings_with_ai(file_bytes, media_type, target_names, api_key=None, model=None):
    names_text = "\n".join(f"- {n}" for n in target_names)
    prompt = COUNT_PROMPT_TEMPLATE.format(names=names_text)
    raw = _call_gemini_raw(file_bytes, media_type, prompt, api_key, model)
    data = _extract_json(raw, "{", "}")
    if not isinstance(data, dict):
        raise ValueError("النموذج لم يرجع كائن أعداد صالح.")
    return {str(k).strip(): float(v or 0) for k, v in data.items()}


def read_drawing(file_bytes, media_type, api_key=None, model=None):
    raw = _call_gemini_raw(file_bytes, media_type, FULL_DRAWING_PROMPT, api_key, model)
    return _clean_rows(_extract_json(raw, "[", "]"))
