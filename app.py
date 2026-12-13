# حاسبة القواعد المجانية: ترفع ملف PDF للمخطط وهي تعد القواعد وتحسب تلقائياً.
# شغلها بـ:  streamlit run app.py
import hashlib
import io
import re
import unicodedata
from pathlib import Path

import pandas as pd
import pdfplumber
import streamlit as st

from footings import calculate, missing_fields, COVER

st.set_page_config(page_title="حاسبة القواعد", layout="wide")
st.markdown("""
<style>
    .stApp, [data-testid="stSidebar"], [data-testid="stHeader"], .main {
        direction: rtl;
        text-align: right;
    }
    p, h1, h2, h3, h4, h5, h6, label, .stMarkdown, .stAlert, .stRadio, .stCheckbox {
        direction: rtl;
        text-align: right;
    }
    input, textarea, [data-baseweb="select"] {
        direction: rtl;
        text-align: right;
    }
</style>
""", unsafe_allow_html=True)

st.title("حاسبة القواعد")
st.caption("نسخة مجانية بالكامل: ارفع ملف PDF وسيتولى التطبيق عد القواعد وحساب الكميات تلقائياً.")

COLUMNS = ["name", "count", "length", "width", "depth", "plain_length",
           "plain_width", "plain_depth", "bars_per_m", "diameter", "layers"]
LABELS = {"name": "النموذج", "count": "العدد", "length": "الطول", "width": "العرض",
          "depth": "العمق", "plain_length": "طول عادية", "plain_width": "عرض عادية",
          "plain_depth": "عمق عادية", "bars_per_m": "أسياخ/م", "diameter": "القطر",
          "layers": "الطبقات"}

DEFAULT_FOOTINGS = [
    {"name": "ق ر", "length": 1.00, "width": 1.00, "depth": 0.30, "plain_length": 1.20, "plain_width": 1.20, "plain_depth": 0.10, "bars_per_m": 5, "diameter": 14.0, "layers": 1},
    {"name": "ق /", "length": 1.20, "width": 1.00, "depth": 0.40, "plain_length": 1.40, "plain_width": 1.20, "plain_depth": 0.10, "bars_per_m": 5, "diameter": 14.0, "layers": 1},
    {"name": "ق /١", "length": 1.40, "width": 1.20, "depth": 0.40, "plain_length": 1.60, "plain_width": 1.40, "plain_depth": 0.10, "bars_per_m": 5, "diameter": 14.0, "layers": 1},
    {"name": "ق ١", "length": 1.60, "width": 1.30, "depth": 0.45, "plain_length": 1.80, "plain_width": 1.50, "plain_depth": 0.10, "bars_per_m": 6, "diameter": 14.0, "layers": 1},
    {"name": "ق ٢", "length": 1.80, "width": 1.40, "depth": 0.45, "plain_length": 2.00, "plain_width": 1.60, "plain_depth": 0.10, "bars_per_m": 6, "diameter": 14.0, "layers": 1},
    {"name": "ق ٣", "length": 2.00, "width": 1.50, "depth": 0.50, "plain_length": 2.20, "plain_width": 1.70, "plain_depth": 0.10, "bars_per_m": 6, "diameter": 14.0, "layers": 1},
    {"name": "ق ٤", "length": 2.15, "width": 1.55, "depth": 0.50, "plain_length": 2.35, "plain_width": 1.75, "plain_depth": 0.10, "bars_per_m": 6, "diameter": 14.0, "layers": 1},
    {"name": "ق ٥", "length": 2.35, "width": 1.65, "depth": 0.55, "plain_length": 2.55, "plain_width": 1.85, "plain_depth": 0.10, "bars_per_m": 7, "diameter": 14.0, "layers": 1},
    {"name": "ق ٦", "length": 2.50, "width": 1.70, "depth": 0.55, "plain_length": 2.70, "plain_width": 1.90, "plain_depth": 0.10, "bars_per_m": 7, "diameter": 14.0, "layers": 1},
    {"name": "ق م", "length": 2.30, "width": 2.20, "depth": 0.40, "plain_length": 2.50, "plain_width": 2.40, "plain_depth": 0.10, "bars_per_m": 5, "diameter": 14.0, "layers": 2},
]

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_JUNK = re.compile(r"[\sـ‎‏\u202a-\u202e\u2066-\u2069]")


def norm_ar(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").translate(_DIGITS)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return _JUNK.sub("", s)


def _fill_defaults(df: pd.DataFrame) -> pd.DataFrame:
    out = df[COLUMNS].copy()
    out["plain_depth"] = pd.to_numeric(out["plain_depth"], errors="coerce").fillna(0.10)
    out["diameter"] = pd.to_numeric(out["diameter"], errors="coerce").fillna(14.0)
    out["layers"] = pd.to_numeric(out["layers"], errors="coerce").fillna(1.0)
    return out


def load_base_table() -> pd.DataFrame:
    csv_file = Path(__file__).resolve().parent / "footings.csv"
    if csv_file.exists():
        try:
            df = pd.read_csv(csv_file)
            if not df.empty and "name" in df.columns:
                for col in COLUMNS:
                    if col not in df.columns:
                        df[col] = None
                return _fill_defaults(df)
        except Exception:
            pass
    return _fill_defaults(pd.DataFrame(DEFAULT_FOOTINGS)[COLUMNS])


def _name_variants(name: str) -> list[str]:
    base = norm_ar(name)
    if not base:
        return []
    no_slash = re.sub(r"[/\\\-_]+", "", base)
    candidates = {base, base[::-1], no_slash, no_slash[::-1]}
    return [c for c in candidates if len(c) >= 1]


def _count_in_text_smart(text: str, names: list[str], counts: dict[str, int]) -> None:
    compact = norm_ar(text)
    if not compact:
        return
    for n in names:
        variants = _name_variants(n)
        best_hits = 0
        for v in variants:
            if v in ("ق", "م"):
                pattern = rf"(?<![ا-ي0-9]){re.escape(v)}(?![ا-ي0-9])"
            else:
                pattern = re.escape(v)
            hits = len(re.findall(pattern, compact))
            if hits > best_hits:
                best_hits = hits
        counts[n] += best_hits


def count_from_pdf_text(pdf_bytes: bytes, names: list[str]) -> tuple[dict[str, int], int]:
    counts = {n: 0 for n in names}
    total_words = 0
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            raw = page.extract_text() or ""
            total_words += len(raw.split())
            _count_in_text_smart(raw, names, counts)
    return counts, total_words


def count_from_pdf_ocr(pdf_bytes: bytes, names: list[str]) -> tuple[dict[str, int], bool]:
    """قراءة مجانية للصور عبر Tesseract OCR إذا كان متوفراً. يرجع (counts, هل_نجح_OCR)."""
    counts = {n: 0 for n in names}
    try:
        import pytesseract
    except ImportError:
        return counts, False

    ocr_worked = False
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                img = page.to_image(resolution=300).original.convert("RGB")
                ocr_text = pytesseract.image_to_string(img, lang="ara+eng", config="--psm 6") or ""
                if ocr_text.strip():
                    ocr_worked = True
                _count_in_text_smart(ocr_text, names, counts)
    except Exception:
        return counts, False
    return counts, ocr_worked


def show_results(edited: pd.DataFrame, waste_pct: float, cover_m: float):
    ready, incomplete = [], []
    for rec in edited.to_dict("records"):
        rec = {k: (None if pd.isna(v) else v) for k, v in rec.items()}
        if not rec.get("name"):
            continue
        if rec.get("plain_depth") is None:
            rec["plain_depth"] = 0.10
        if rec.get("diameter") is None:
            rec["diameter"] = 14.0
        if rec.get("layers") is None:
            rec["layers"] = 1.0
        bad = missing_fields(rec)
        if bad:
            incomplete.append(f"{rec['name']} (ناقص: {', '.join(LABELS[b] for b in bad)})")
        else:
            ready.append(rec)

    if incomplete:
        st.warning("هذه القواعد فيها قيم ناقصة ولم تدخل في الحساب:\n\n- " + "\n- ".join(incomplete))

    if ready:
        results, total = calculate(ready, waste_pct / 100.0, cover_m)
        out = pd.DataFrame(results + [total]).rename(columns={
            "name": "النموذج",
            "count": "العدد",
            "concrete": "خرسانة مسلحة م³",
            "plain": "خرسانة عادية م³",
            "steel": "حديد كجم",
        })
        st.subheader("النتائج النهائية")
        st.dataframe(out.style.format({
            "خرسانة مسلحة م³": "{:.2f}",
            "خرسانة عادية م³": "{:.2f}",
            "حديد كجم": "{:.0f}",
            "العدد": "{:.0f}",
        }))
        st.download_button(
            "تحميل النتائج (CSV)",
            out.to_csv(index=False).encode("utf-8-sig"),
            "footing_results.csv",
            "text/csv",
        )


with st.sidebar:
    st.header("الإعدادات")
    waste = st.number_input("هالك الحديد %", 0.0, 30.0, 0.0)
    cover = st.number_input("الغطاء الخرساني (م)", 0.02, 0.15, COVER, step=0.005, format="%.3f")
    enable_ocr = st.checkbox("محاولة قراءة المخطط المصور مجاناً (OCR)", value=True)

uploaded = st.file_uploader("ارفع ملف المخطط (PDF)", type=["pdf"])
if not uploaded:
    st.info("ارفع ملف PDF وسيتولى التطبيق حساب الكميات تلقائياً وبشكل مجاني.")
    st.stop()

pdf_bytes = uploaded.getvalue()
file_id = hashlib.md5(pdf_bytes).hexdigest()
state_key = f"{file_id}_{enable_ocr}"

if st.session_state.get("free_state_key") != state_key:
    base_df = load_base_table()
    names = base_df["name"].astype(str).tolist()
    counts, word_count = count_from_pdf_text(pdf_bytes, names)
    ocr_used = False
    if word_count == 0 and enable_ocr:
        with st.spinner("الملف مصور بدون نص، جاري محاولة العد مجاناً عبر OCR..."):
            counts, ocr_used = count_from_pdf_ocr(pdf_bytes, names)

    base_df["count"] = base_df["name"].astype(str).map(counts).fillna(0).astype(float)
    st.session_state["free_state_key"] = state_key
    st.session_state["free_words"] = word_count
    st.session_state["free_ocr_used"] = ocr_used
    st.session_state["free_df"] = base_df
    st.session_state["free_ver"] = st.session_state.get("free_ver", 0) + 1

if st.session_state.get("free_words", 0) == 0:
    if st.session_state.get("free_ocr_used"):
        st.info("تم إجراء عدّ أولي مجاني من المخطط المصور عبر OCR؛ يُنصح بمراجعة الأعداد في الجدول قبل الاعتماد.")
    else:
        st.info("الملف المرفوع صورة بدون نص، وتم تحميل القيم الافتراضية؛ يمكنك تعديل الأعداد مباشرة والنتائج تُحسب فوراً.")

edited = st.data_editor(
    st.session_state["free_df"],
    num_rows="dynamic",
    key=f"free_editor_{st.session_state.get('free_ver', 0)}",
    column_config={
        **{k: st.column_config.Column(v) for k, v in LABELS.items()},
        "count": st.column_config.NumberColumn("العدد", min_value=0, step=1, format="%d"),
    },
)

show_results(edited, waste, cover)
