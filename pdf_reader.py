# قراءة PDF محليًا ومجانًا، دون أي API خارجي.
# يدعم ملفات PDF النصية والملفات المصوّرة عبر Tesseract OCR.

import io
import re
import unicodedata
from collections import defaultdict

_DIGITS = {}
for i in range(10):
    _DIGITS[0x660 + i] = 48 + i
    _DIGITS[0x6F0 + i] = 48 + i

_JUNK_CHARS = (
    [0x640, 0x200E, 0x200F]
    + list(range(0x202A, 0x202F))
    + list(range(0x2066, 0x206A))
)
_JUNK = re.compile(r"[\s" + "".join(chr(c) for c in _JUNK_CHARS) + r"]+")


def normalize(text):
    text = unicodedata.normalize("NFKC", text or "").translate(_DIGITS)
    return _JUNK.sub("", text).upper()


def page_count(pdf_bytes):
    import fitz
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return len(doc)


def _render_page(pdf_bytes, page_number, dpi=300):
    import fitz
    from PIL import Image
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        page = doc[page_number - 1]
        pix = page.get_pixmap(
            matrix=fitz.Matrix(dpi / 72, dpi / 72),
            alpha=False
        )
        return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def _ocr_image(image, lang="ara+eng", psm=11):
    import pytesseract
    config = f"--oem 3 --psm {psm}"
    try:
        return pytesseract.image_to_string(image, lang=lang, config=config)
    except Exception:
        # بعض البيئات لا تثبت حزمة اللغة العربية؛ نحاول الإنجليزية بدل توقف التطبيق.
        return pytesseract.image_to_string(image, lang="eng", config=config)


def extract_page_text(pdf_bytes, page_number):
    """يستخرج النص الأصلي أولًا، ثم يستخدم OCR إذا كان النص قليلًا."""
    import fitz
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        text = doc[page_number - 1].get_text("text") or ""
    if len(normalize(text)) >= 25:
        return text, "PDF"
    image = _render_page(pdf_bytes, page_number, dpi=300)
    return _ocr_image(image, psm=11), "OCR"


def find_table_pages(pdf_bytes):
    """اكتشاف أولي لصفحات جداول القواعد. يمكن للمستخدم تعديل الصفحات يدويًا."""
    found = []
    for page in range(1, page_count(pdf_bytes) + 1):
        text, _method = extract_page_text(pdf_bytes, page)
        compact = normalize(text)
        english = "SCHEDULEOFFOOTINGS" in compact or (
            "FOOTINGS" in compact and "PLAIN" in compact
        )
        arabic = "جدولالقواعد" in compact or "القواعد" in compact
        if english or arabic:
            found.append(page)
    return found


def extract_table_text(pdf_bytes, pages):
    """يجمع النص من صفحات الجدول؛ الناتج للمراجعة وليس اعتمادًا هندسيًا تلقائيًا."""
    parts = []
    for page in pages:
        text, method = extract_page_text(pdf_bytes, page)
        parts.append(f"--- الصفحة {page} | طريقة القراءة: {method} ---\n{text}")
    return "\n\n".join(parts)


def suggest_table_rows(extracted_text):
    """
    ينشئ صفوفًا أولية من أسماء النماذج التي قد تظهر في OCR.
    لا يخمّن المقاسات أو التسليح؛ يتركها فارغة لتأكيد المستخدم.
    """
    candidates = []
    patterns = [
        r"(?:FOOTING|قاعدة)\s*([A-Z0-9\u0600-\u06FF/\\_-]{1,12})",
        r"([ق]\s*[/\\]?\s*[0-9\u0660-\u0669\u06F0-\u06F9]*)",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, extracted_text, flags=re.IGNORECASE):
            name = re.sub(r"\s+", " ", match.group(0)).strip()
            if name and name not in candidates:
                candidates.append(name)

    # لا نضيف أسماء غير مؤكدة إن لم يتعرف OCR عليها.
    rows = []
    for name in candidates[:30]:
        rows.append({
            "name": name,
            "count": None,
            "length": None,
            "width": None,
            "depth": None,
            "plain_length": None,
            "plain_width": None,
            "plain_depth": 0.10,
            "bars_per_m": None,
            "diameter": 14.0,
            "layers": 1.0,
        })
    return rows


def _token_lines_from_text(text):
    lines = []
    for line in (text or "").splitlines():
        tokens = [x for x in re.split(r"\s+", line.strip()) if x]
        if tokens:
            lines.append(tokens)
    return lines


def _ocr_lines(image):
    """يرجع كلمات OCR مجمعة حسب السطر."""
    import pytesseract
    from pytesseract import Output
    try:
        data = pytesseract.image_to_data(
            image, lang="ara+eng",
            config="--oem 3 --psm 11",
            output_type=Output.DICT
        )
    except Exception:
        data = pytesseract.image_to_data(
            image, lang="eng",
            config="--oem 3 --psm 11",
            output_type=Output.DICT
        )

    grouped = defaultdict(list)
    for i, word in enumerate(data["text"]):
        word = (word or "").strip()
        if not word:
            continue
        key = (
            data["page_num"][i],
            data["block_num"][i],
            data["par_num"][i],
            data["line_num"][i],
        )
        grouped[key].append((data["left"][i], word))

    lines = []
    for values in grouped.values():
        values.sort(key=lambda item: item[0])
        lines.append([word for _x, word in values])
    return lines, sum(len(x) for x in lines)


def _variants(token):
    return {token, token[::-1]}


def count_in_words(lines, names):
    lookup = {}
    for name in names:
        key = normalize(name)
        if not key:
            continue
        for variant in _variants(key):
            lookup.setdefault(variant, name)

    counts = {name: 0 for name in names}
    for line in lines:
        tokens = [normalize(token) for token in line if normalize(token)]
        i = 0
        while i < len(tokens):
            hit = None
            for size in (3, 2, 1):
                if i + size > len(tokens):
                    continue
                chunk = tokens[i:i + size]
                for candidate in ("".join(chunk), "".join(reversed(chunk))):
                    if candidate in lookup:
                        hit = (lookup[candidate], size)
                        break
                if hit:
                    break
            if hit:
                counts[hit[0]] += 1
                i += hit[1]
            else:
                i += 1
    return counts


def count_labels_text(pdf_bytes, names, pages):
    """يعدّ من نص PDF، ويستخدم OCR للصفحة إذا لم يكن فيها نص قابل للاستخراج."""
    import fitz
    total = {name: 0 for name in names}
    words_seen = 0

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page_number in pages:
            text = doc[page_number - 1].get_text("text") or ""
            if len(normalize(text)) >= 10:
                lines = _token_lines_from_text(text)
                words_seen += sum(len(line) for line in lines)
            else:
                image = _render_page(pdf_bytes, page_number, dpi=300)
                lines, word_count = _ocr_lines(image)
                words_seen += word_count

            page_counts = count_in_words(lines, names)
            for name, count in page_counts.items():
                total[name] += count

    return total, words_seen


def count_labels_by_page(pdf_bytes, names, pages=None):
    """يرجع ({رقم الصفحة: {اسم القاعدة: العدد}}, {رقم الصفحة: عدد الكلمات})."""
    if pages is None:
        pages = list(range(1, page_count(pdf_bytes) + 1))

    per_page = {}
    words = {}
    for page_number in pages:
        counts, word_count = count_labels_text(
            pdf_bytes, names, [page_number]
        )
        per_page[page_number] = counts
        words[page_number] = word_count
    return per_page, words

