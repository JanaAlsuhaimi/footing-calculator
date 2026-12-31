import io
import re

try:
    import fitz
except ImportError:
    fitz = None

from PIL import Image, ImageDraw

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

COLOR_PALETTE = [
    (220, 53, 69),
    (13, 110, 253),
    (25, 135, 84),
    (255, 140, 0),
    (111, 66, 193),
    (13, 202, 240),
    (214, 51, 132),
    (32, 201, 151),
]


def _require_fitz():
    if fitz is None:
        raise ImportError("ثبّت مكتبة pymupdf: pip install pymupdf")


def normalize_label(text):
    if not text:
        return ""
    s = str(text).translate(ARABIC_DIGITS).replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s).strip().upper()


def _compact_label(text):
    return re.sub(r"[\s\-_]+", "", normalize_label(text))


def inspect_pdf(pdf_bytes):
    _require_fitz()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages = []
    try:
        for i, page in enumerate(doc):
            raw_text = (page.get_text("text") or "").strip()
            is_vector = len(raw_text) >= 15
            pages.append(
                {
                    "index": i,
                    "label": f"صفحة {i + 1} ({'Vector نصي' if is_vector else 'صورة/رسم'})",
                    "is_vector": is_vector,
                    "char_count": len(raw_text),
                    "width": page.rect.width,
                    "height": page.rect.height,
                }
            )
    finally:
        doc.close()
    return pages


def render_page_png(pdf_bytes, page_index=0, zoom=2.0, rotate=0):
    _require_fitz()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = doc[page_index]
        mat = fitz.Matrix(zoom, zoom).prerotate(rotate)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def crop_png_by_ratio(png_bytes, box_ratio):
    img = Image.open(io.BytesIO(png_bytes))
    w, h = img.size
    x0, y0, x1, y1 = box_ratio
    crop_box = (
        max(0, int(x0 * w)),
        max(0, int(y0 * h)),
        min(w, int(x1 * w)),
        min(h, int(y1 * h)),
    )
    out = io.BytesIO()
    img.crop(crop_box).save(out, format="PNG")
    return out.getvalue()


def draw_crop_preview(png_bytes, schedule_box=None, plan_box=None):
    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = img.size

    if schedule_box is not None:
        x0, y0, x1, y1 = schedule_box
        draw.rectangle(
            (x0 * w, y0 * h, x1 * w, y1 * h),
            fill=(25, 135, 84, 30),
            outline=(25, 135, 84, 240),
            width=4,
        )

    if plan_box is not None:
        x0, y0, x1, y1 = plan_box
        draw.rectangle(
            (x0 * w, y0 * h, x1 * w, y1 * h),
            fill=(13, 110, 253, 25),
            outline=(13, 110, 253, 240),
            width=4,
        )

    out = io.BytesIO()
    Image.alpha_composite(img, overlay).convert("RGB").save(out, format="PNG")
    return out.getvalue()


def _extract_spans(page):
    data = page.get_text("dict")
    spans = []
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            line_spans = line.get("spans", [])
            if not line_spans:
                continue
            for sp in line_spans:
                txt = (sp.get("text") or "").strip()
                if txt:
                    spans.append({"text": txt, "bbox": tuple(sp["bbox"])})
            # دمج مقاطع السطر الواحد للأسماء متعددة الكلمات مثل "ق ١"
            if len(line_spans) > 1:
                full_text = " ".join((sp.get("text") or "").strip() for sp in line_spans).strip()
                if full_text:
                    bbox = (
                        min(sp["bbox"][0] for sp in line_spans),
                        min(sp["bbox"][1] for sp in line_spans),
                        max(sp["bbox"][2] for sp in line_spans),
                        max(sp["bbox"][3] for sp in line_spans),
                    )
                    spans.append({"text": full_text, "bbox": bbox})
    return spans


def _is_inside_box(bbox, box):
    if box is None:
        return False
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _is_duplicate_hit(existing_hits, name, bbox, tol=8.0):
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    for h in existing_hits:
        if h["name"] != name:
            continue
        ox = (h["bbox"][0] + h["bbox"][2]) / 2.0
        oy = (h["bbox"][1] + h["bbox"][3]) / 2.0
        if abs(cx - ox) <= tol and abs(cy - oy) <= tol:
            return True
    return False


def match_labels_in_spans(spans, target_names, exclude_box=None):
    targets = []
    for raw_name in target_names:
        clean = str(raw_name).strip()
        compact = _compact_label(clean)
        if clean and compact:
            targets.append((clean, compact))
    # الأطول أولاً لتجنب مطابقة F1 مع F10
    targets.sort(key=lambda pair: len(pair[1]), reverse=True)

    counts = {name: 0 for name, _ in targets}
    hits = []

    for sp in spans:
        bbox = sp["bbox"]
        if _is_inside_box(bbox, exclude_box):
            continue
        norm_text = _compact_label(sp["text"])
        if not norm_text:
            continue

        for orig_name, compact_target in targets:
            if norm_text == compact_target:
                if not _is_duplicate_hit(hits, orig_name, bbox):
                    counts[orig_name] += 1
                    hits.append({"name": orig_name, "bbox": bbox})
                break

    return counts, hits


def count_footings_from_pdf(pdf_bytes, page_index=0, target_names=None, exclude_box_ratio=None):
    _require_fitz()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = doc[page_index]
        raw_text = (page.get_text("text") or "").strip()
        is_vector = len(raw_text) >= 15
        if not is_vector or not target_names:
            return {}, [], is_vector

        rect = page.rect
        exclude_box = None
        if exclude_box_ratio is not None:
            rx0, ry0, rx1, ry1 = exclude_box_ratio
            exclude_box = (
                rx0 * rect.width,
                ry0 * rect.height,
                rx1 * rect.width,
                ry1 * rect.height,
            )

        spans = _extract_spans(page)
        counts, hits = match_labels_in_spans(spans, target_names, exclude_box)
        return counts, hits, True
    finally:
        doc.close()


def render_annotated_page(pdf_bytes, page_index=0, hits=None, exclude_box_ratio=None, zoom=2.0):
    png_bytes = render_page_png(pdf_bytes, page_index=page_index, zoom=zoom)
    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    w, h = img.size
    if exclude_box_ratio is not None:
        rx0, ry0, rx1, ry1 = exclude_box_ratio
        draw.rectangle(
            (rx0 * w, ry0 * h, rx1 * w, ry1 * h),
            fill=(220, 53, 69, 30),
            outline=(220, 53, 69, 200),
            width=3,
        )

    name_colors = {}
    for hit in hits or []:
        name = hit["name"]
        if name not in name_colors:
            name_colors[name] = COLOR_PALETTE[len(name_colors) % len(COLOR_PALETTE)]
        color = name_colors[name]
        x0, y0, x1, y1 = [c * zoom for c in hit["bbox"]]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        radius = max((x1 - x0) / 2.0, (y1 - y0) / 2.0) + 6
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            outline=color + (235,),
            fill=color + (45,),
            width=3,
        )

    out = io.BytesIO()
    Image.alpha_composite(img, overlay).convert("RGB").save(out, format="PNG")
    return out.getvalue(), name_colors


def validate_footings(rows):
    warnings = []
    seen = set()
    for row in rows:
        name = str(row.get("name", "")).strip()
        if not name:
            warnings.append("يوجد صف بدون اسم قاعدة.")
            continue
        if name in seen:
            warnings.append(f"اسم القاعدة مكرر في الجدول: {name}")
        seen.add(name)

        count = float(row.get("count") or 0)
        length = float(row.get("length") or 0)
        width = float(row.get("width") or 0)
        depth = float(row.get("depth") or 0)
        plain_l = float(row.get("plain_length") or 0)
        plain_w = float(row.get("plain_width") or 0)

        if count <= 0:
            warnings.append(f"القاعدة '{name}' عددها 0 — تحقق من تطابق الاسم مع المخطط.")
        if length <= 0 or width <= 0 or depth <= 0:
            warnings.append(f"القاعدة '{name}' تحتوي أبعاد مسلحة غير صالحة.")
        if plain_l > 0 and plain_l < length:
            warnings.append(f"القاعدة '{name}': طول العادية أصغر من طول المسلحة.")
        if plain_w > 0 and plain_w < width:
            warnings.append(f"القاعدة '{name}': عرض العادية أصغر من عرض المسلحة.")
    return warnings
