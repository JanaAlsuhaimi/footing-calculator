# قراءة ملف PDF لمخطط إنشائي:
#   1) نكتشف صفحات جدول القواعد
#   2) Claude يقرأ الجدول (المقاسات والتسليح) من تلك الصفحات
#   3) نعد القواعد من نص اللوحة نفسها (دقيق، بدون ذكاء اصطناعي)
#      وإذا اللوحة صورة بدون نص نقدر نطلب تقدير من Claude (غير مضمون)
import base64
import io
import json
import re
import unicodedata

MODEL = "claude-sonnet-5-5"

# أرقام هندية وفارسية -> عادية (مكتوبة بالأكواد عشان ما تتخرب بالنسخ واللصق)
_DIGITS = {}
for _i in range(10):
    _DIGITS[0x660 + _i] = 48 + _i
    _DIGITS[0x6F0 + _i] = 48 + _i
# رموز نشيلها: المسافات، التطويل، ورموز اتجاه النص
_JUNK_CHARS = [0x640, 0x200E, 0x200F] + list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))
_JUNK = re.compile("[\\s" + "".join(chr(c) for c in _JUNK_CHARS) + "]")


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
    s = str(value).translate(_DIGITS).replace(chr(0x66B), ".").replace(",", ".").strip()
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
    """أرقام الصفحات (تبدأ من 1) اللي فيها جدول القواعد. نعتمد على النص، فلو الملف مسحوب كصورة يرجع قائمة فاضية."""
    import pdfplumber
    found = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            raw = page.extract_text() or ""
            text = normalize(raw).upper()
            has_english = "FOOTINGS" in text and "ITEM" in text
            # العربي ممكن يطلع معكوس من بعض الملفات، فنفحص الاتجاهين
            has_arabic = "القواعد" in text or "القواعد"[::-1] in text
            if has_english or (has_arabic and "FOOTINGS" in text):
                found.append(i)
    return found


def extract_pages(pdf_bytes, pages):
    """ملف PDF جديد فيه الصفحات المطلوبة فقط (أصغر وأرخص للإرسال لـ Claude)."""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for p in pages:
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

TABLE_KEYS = ["name", "length", "width", "depth", "plain_length", "plain_width",
              "plain_depth", "bars_per_m", "diameter", "layers"]


def _ask(client, content, max_tokens=4000):
    message = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": content}],
    )
    return "".join(b.text for b in message.content if b.type == "text")


def parse_json(text, opener="[", closer="]"):
    """ياخذ الجزء اللي بين أول فتحة وآخر إغلاق ويقرأه JSON."""
    return json.loads(text[text.index(opener): text.rindex(closer) + 1])


def clean_table(rows):
    """ينظف صفوف الجدول القادمة من Claude: أرقام عادية، مفاتيح كاملة، وتصحيح اللي مقلوب بين القطر والعدد."""
    cleaned = []
    for r in rows:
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
        # لو القطر طلع أصغر من عدد الأسياخ فالأرجح انقلبوا
        d, b = row["diameter"], row["bars_per_m"]
        if d is not None and b is not None and d < b:
            row["diameter"], row["bars_per_m"] = b, d
        cleaned.append(row)
    return cleaned


def read_table_ai(client, pdf_bytes, table_pages):
    """يرسل صفحات الجدول لـ Claude ويرجع قائمة الصفوف."""
    small = extract_pages(pdf_bytes, table_pages)
    data = base64.standard_b64encode(small).decode()
    content = [
        {"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf", "data": data}},
        {"type": "text", "text": TABLE_PROMPT},
    ]
    return clean_table(parse_json(_ask(client, content)))


# ---------------------------------------------------------------- عد القواعد من نص اللوحة

def _variants(token):
    """النص كما هو ومعكوسا، لأن بعض ملفات PDF تخزن العربي بالعكس."""
    return {token, token[::-1]}


def count_in_words(lines, names):
    """lines: قائمة أسطر، كل سطر قائمة نصوص مرتبة من اليسار لليمين.
    يرجع قاموس {الاسم: العدد}. نطابق الاسم كاملا فقط، فـ "ق/" ما تدخل في "ق/١".
    نجرب 3 كلمات متجاورة ثم 2 ثم كلمة، لأن الاسم ممكن يتقطع ("ق" و"/" و"١")."""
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
                # الكلمات ممكن تترتب باتجاهين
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
            lines, n = _page_lines(pdf.pages[p - 1])
            words_seen += n
            for name, c in count_in_words(lines, names).items():
                total[name] += c
    return total, words_seen


def count_labels_by_page(pdf_bytes, names):
    """يعد الأسماء في كل صفحات الملف. يرجع (per_page, words): العد لكل صفحة وعدد كلمات النص فيها."""
    import pdfplumber
    per_page, words = {}, {}
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            lines, n = _page_lines(page)
            per_page[i] = count_in_words(lines, names)
            words[i] = n
            flush = getattr(page, "flush_cache", None)
            if flush:
                flush()
    return per_page, words


# ---------------------------------------------------------------- تقدير بالعين (احتياطي)

COUNT_PROMPT = """هذه لوحة قواعد من مخطط إنشائي. عد كم مرة تظهر كل قاعدة من الأسماء التالية في اللوحة (كل رمز قاعدة مكتوب بجانب مستطيل القاعدة يحسب مرة): {names}
لا تعد الجدول ولا الملاحظات. أرجع JSON فقط على شكل كائن {{"الاسم": العدد}}."""


def render_page(pdf_bytes, page_number, max_side=3000):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        img = pdf.pages[page_number - 1].to_image(resolution=110).original.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def count_labels_ai(client, pdf_bytes, names, pages):
    """تقدير بالعين. أقل دقة من العد النصي، ولازم المستخدم يراجعه."""
    total = {n: 0 for n in names}
    for p in pages:
        image = base64.standard_b64encode(render_page(pdf_bytes, p)).decode()
        content = [
            {"type": "image", "source": {
                "type": "base64", "media_type": "image/jpeg", "data": image}},
            {"type": "text", "text": COUNT_PROMPT.format(names="، ".join(names))},
        ]
        try:
            result = parse_json(_ask(client, content, 1000), "{", "}")
        except (ValueError, json.JSONDecodeError):
            continue
        for name in names:
            c = to_float(result.get(name))
            if c:
                total[name] += int(c)
    return total
