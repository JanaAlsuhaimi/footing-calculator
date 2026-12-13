# حاسبة القواعد المجانية: ترفع ملف PDF وهي تعد وتحسب تلقائياً، مع إمكانية الإدخال اليدوي في أي وقت.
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
st.caption("نسخة مجانية بالكامل: ارفع ملف PDF للحساب التلقائي، أو أدخل وعدّل الأعداد والنماذج يدوياً في الجدول.")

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
    out["count"] = pd.to_numeric(out["count"], errors="coerce").fillna(0.0)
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


def _extract_page_all_text(page) -> str:
    parts = [page.extract_text() or ""]
    for tbl in (page.extract_tables() or []):
        for row in (tbl or []):
            for cell in (row or []):
                if cell:
                    parts.append(str(cell))
    return "\n".join(parts)


def count_from_pdf_text(
    pdf_
