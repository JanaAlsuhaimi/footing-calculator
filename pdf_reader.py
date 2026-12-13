# قراءة ملف PDF لمخطط إنشائي:
#   1) نكتشف صفحات جدول القواعد (من النص، أو نرجع كل الصفحات لو الملف صوراً)
#   2) Claude يقرأ الجدول (المقاسات والتسليح) من تلك الصفحات أو صورها
#   3) نعد القواعد من نص اللوحة، وإذا لم يوجد نص نستخدم الرؤية بدقة أعلى

import base64
import io
import json
import re
import unicodedata

MODEL = "claude-sonnet-5-5"

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_JUNK = re.compile(r"[\sـ‎‏‪-‮⁦-⁩]")


def normalize(text):
    """يوحد النص: يحول الأرقام الهندية، يشيل المسافات والتطويل، ويفك أشكال الحروف."""
    text = unicodedata.normalize("NFKC", text or "").translate(_DIGITS)
    return _JUNK.sub("", text)


def to_float(value):
    """يحول أي قيمة لرقم: يقبل الفاصلة العشرية والأرقام الهندية. يرجع None لو فاضية."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).translate(_DIGITS).replace("٫", ".").replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------------------------------------------- الصفحات

def page_count(pdf_bytes):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return len(pdf.pages)


def find_table_pages(pdf_bytes):
    """أرقام الصفحات (تبدأ من 1) اللي فيها جدول القواعد. إذا لم يجد نصاً يرجع كل الصفحات كخيار احتياطي."""
    import pdfplumber
    found = []
    any_text = False
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            raw = page.extract_text() or ""
            if raw.strip():
                any_text = True
            text = normalize(raw).upper()
            has_english = "FOOTINGS" in text and "ITEM" in text
            has_arabic = "القواعد" in text or "القواعد"[::-1] in text
            if has_english or has_arabic:
                found.append(i)
    if found:
        return found
    if not any_text:
        total = page_count(pdf_bytes)
        return list(range(1, total + 1))
    return []


def extract_pages(pdf_bytes, pages):
    """ملف PDF جديد فيه الصفحات المطلوبة فقط."""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    total = len(reader.pages)
    for p in pages:
        if 1 <= p <= total:
            writer.add_page(reader.pages[p - 1])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# ---------------------------------------------------------------- قراءة الجدول بـ Claude

TABLE_PROMPT = """هذا ملف من مخطط إنشائي فيه "جدول القواعد" (القواعد المسلحة والقواعد العادية).
استخرج كل صف في الجدول (كل نموذج قاعدة) كما هو مكتوب، ولا تخمن ولا تعد القواعد في اللوحة.

أرجع JSON فقط: قائمة عناصر بهذه المفاتيح:
- name: اسم النموذج كما في الجدول (مثل "ق ١" أو "ق /١" أو "ق م")
- length, width, depth: طول وعرض وعمق القاعدة المسلحة بالمتر
- plain_length, plain_width, plain_depth: طول وعرض وعمق القاعدة العادية بالمتر
- bars_per_m: عدد الأسياخ في المتر الطولي
- diameter: قطر السيخ بالملم
- layers: عدد طبقات التسليح (1 أو 2). الافتراضي 1، وتكون 2 إذا ذكر الجدول "طبقتين" أو تسليحا علويا وسفليا للقاعدة

ملاحظات مهمة:
- الأرقام قد تكون هندية (١٢٣) والفاصلة هي العلامة العشرية: "١,٢٠" تعني 1.20 و"٠,١٠" تعني 0.10. أرجعها أرقاما عادية.
- التسليح يظهر مثل 14Ø5 ويعني 5 أسياخ قطر 14 ملم في المتر: القطر هو الرقم الكبير (عادة 10 إلى 32) وعدد الأسياخ في المتر هو الرقم الصغير (عادة 3 إلى 12).
- إذا كانت قيمة غير مكتوبة في الجدول (مثل "من الرسم") ضع null ولا تخترع رقما.
- لا تتجاوز صفوف الجدول: لا تضف جدول الشداد أو أي جدول آخر.
- أرجع JSON فقط بدون أي شرح."""

TABLE_KEYS = [
    "name", "length", "width", "depth",
    "plain_length", "plain_width", "plain_depth",
    "bars_per_m", "diameter", "layers",
]


def _ask(client, content, max_tokens=4000):
    message = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": content}],
    )
    return "".join(b.text for b in message.content if b.type == "text")


def parse_json(text, opener="[", closer="]"):
    """ياخذ الجزء اللي بين أول فتحة وآخر إغلاق ويقرأه JSON."""
    cleaned = re.sub(r"```(?:json)?", "", text or "", flags=re.IGNORECASE).replace("```", "").strip()
    start = cleaned.find(opener)
    end = cleaned.rfind(closer)
    if start == -1 or end == -1 or end < start:
        raise ValueError("لم يتم العثور على JSON صالح في الاستجابة.")
    return json.loads(cleaned[start:end + 1])


def clean_table(rows):
    """ينظف صفوف الجدول القادمة من Claude: أرقام عادية، مفاتيح كاملة، وتصحيح اللي مقلوب بين القطر والعدد."""
    if not isinstance(rows, list):
        return []
    cleaned = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        row = {k: r.get(k) for k in TABLE_KEYS}
        row["name"] = str(row["name"] or "").strip()
        if not row["name"]:
            continue
        for k in TABLE_KEYS[1:]:
            row[k] = to_float(row[k])
        if row["layers"] is None:
            row["layers"] = 1.0
        if row["plain_depth"] is None:
            row["plain_depth"] = 0.10
        d, b = row["diameter"], row["bars_per_m"]
        if d is not None and b is not None and d < b:
            row["diameter"], row["bars_per_m"] = b, d
        cleaned.append(row)
    return cleaned


def read_table_ai(client, pdf_bytes, table_pages):
    """يرسل صفحات الجدول لـ Claude ويرجع قائمة الصفوف (وإذا فشل إرسال PDF يرسلها كصور)."""
    if not table_pages:
        table_pages = [1]
    try:
        small = extract_pages(pdf_bytes, table_pages)
        data = base64.standard_b64encode(small).decode()
        content = [
            {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": data},
            },
            {"type": "text", "text": TABLE_PROMPT},
        ]
        return clean_table(parse_json(_ask(client, content)))
    except Exception:
        content = []
        for p in table_pages[:4]:
            img_b64 = base64.standard_b64encode(render_page(pdf_bytes, p, resolution=220, max_side=3600)).decode()
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64},
            })
        content.append({"type": "text", "text": TABLE_PROMPT})
        return clean_table(parse_json(_ask(client, content)))


# ---------------------------------------------------------------- عد القواعد من نص اللوحة

def _variants(token):
    """النص كما هو ومعكوسا، لأن بعض ملفات PDF تخزن العربي بالعكس."""
    return {token, token[::-1]}


def count_in_words(lines, names):
    """lines: قائمة أسطر، كل سطر قائمة نصوص مرتبة من اليسار لليمين. يرجع قاموس {الاسم: العدد}."""
    lookup = {}
    for name in names:
        key = normalize(name)
        for v in _variants(key):
            lookup.setdefault(v, name)

    counts = {n: 0 for n in names}
    for line in lines:
        toks = [normalize(t) for t in line]
        i = 0
        while i < len(toks):
            hit = None
            for size in (3, 2, 1):
                if i + size > len(toks):
                    continue
                chunk = toks[i:i + size]
                for cand in ("".join(chunk), "".join(reversed(chunk))):
                    if cand in lookup:
                        hit = (lookup[cand], size)
                        break
                if hit:
                    break
            if hit:
                counts[hit[0]] += 1
                i += hit[1]
            else:
                i += 1
    return counts


def _page_lines(page):
    """كلمات الصفحة مجمعة في أسطر ومرتبة من اليسار لليمين."""
    words = page.extract_words(use_text_flow=False, x_tolerance=3, y_tolerance=3)
    words.sort(key=lambda w: (round(w["top"] / 4), w["x0"]))
    lines, current, last_key = [], [], None
    for w in words:
        key = round(w["top"] / 4)
        if last_key is not None and key != last_key:
            lines.append(current)
            current = []
        current.append(w["text"])
        last_key = key
    if current:
        lines.append(current)
    return lines, len(words)


def count_labels_text(pdf_bytes, names, pages):
    """يعد ظهور أسماء القواعد في نص الصفحات المحددة. يرجع (counts, عدد_الكلمات)."""
    import pdfplumber
    total = {n: 0 for n in names}
    words_seen = 0
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for p in pages:
            if 1 <= p <= len(pdf.pages):
                lines, n = _page_lines(pdf.pages[p - 1])
                words_seen += n
                for name, c in count_in_words(lines, names).items():
                    total[name] += c
    return total, words_seen


# ---------------------------------------------------------------- تقدير بالعين (احتياطي)

COUNT_PROMPT = """هذه لوحة قواعد من مخطط إنشائي (قد تكون مدورة أو بزاوية).
عد بدقة كم مرة يظهر كل رمز قاعدة من الأسماء التالية في اللوحة (كل رمز مكتوب بجوار/داخل قاعدة يحسب مرة): {names}
ملاحظات:
- لا تعد الجدول ولا الملاحظات.
- إذا كان الرمز غير ظاهر أو غير واضح تماماً فضعه 0 ولا تخمن.
- أرجع JSON فقط على شكل كائن {{"الاسم": العدد}} بدون أي شرح."""


def render_page(pdf_bytes, page_number, max_side=3800, resolution=220):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        img = pdf.pages[page_number - 1].to_image(resolution=resolution).original.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _match_name(raw_key, names):
    """يطابق مفتاح JSON القادم من النموذج مع أقرب اسم في قائمة النماذج."""
    if raw_key in names:
        return raw_key
    norm_key = normalize(str(raw_key))
    for n in names:
        if normalize(n) == norm_key:
            return n
    return None


def count_labels_ai(client, pdf_bytes, names, pages):
    """تقدير بالعين للوحات المصورة. يُنصح بمراجعته يدوياً في جدول الإدخال."""
    total = {n: 0 for n in names}
    for p in pages:
        image = base64.standard_b64encode(render_page(pdf_bytes, p)).decode()
        content = [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": image},
            },
            {"type": "text", "text": COUNT_PROMPT.format(names="، ".join(names))},
        ]
        try:
            result = parse_json(_ask(client, content, 1200), "{", "}")
        except (ValueError, json.JSONDecodeError):
            continue
        if not isinstance(result, dict):
            continue
        for k, v in result.items():
            matched = _match_name(k, names)
            if matched is not None:
                c = to_float(v)
                if c and c > 0:
                    total[matched] += int(c)
    return total
