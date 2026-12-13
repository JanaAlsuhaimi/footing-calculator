# حاسبة القواعد - نسخة مجانية بدون API
# التشغيل: streamlit run app.py

import hashlib
import pandas as pd
import streamlit as st

import pdf_reader
from footings import calculate, missing_fields, COVER

st.set_page_config(page_title="حاسبة القواعد", layout="wide")
st.markdown(
    "<style>.stApp{direction:rtl;text-align:right}</style>",
    unsafe_allow_html=True
)
st.title("حاسبة القواعد")
st.caption(
    "ارفع ملف PDF. يقرأ التطبيق النصوص أو يستخدم OCR للملفات المصوّرة، "
    "ثم راجع بيانات الجدول والأعداد قبل الحساب."
)

COLUMNS = [
    "name", "count", "length", "width", "depth",
    "plain_length", "plain_width", "plain_depth",
    "bars_per_m", "diameter", "layers"
]
LABELS = {
    "name": "النموذج",
    "count": "العدد",
    "length": "الطول المسلح (م)",
    "width": "العرض المسلح (م)",
    "depth": "العمق المسلح (م)",
    "plain_length": "طول العادية (م)",
    "plain_width": "عرض العادية (م)",
    "plain_depth": "عمق العادية (م)",
    "bars_per_m": "أسياخ/م",
    "diameter": "قطر السيخ (مم)",
    "layers": "الطبقات",
}

def empty_row(name=""):
    return {
        "name": name, "count": None, "length": None, "width": None,
        "depth": None, "plain_length": None, "plain_width": None,
        "plain_depth": 0.10, "bars_per_m": None,
        "diameter": 14.0, "layers": 1.0
    }

def show_calculation(dataframe, waste, cover):
    ready, incomplete = [], []
    for rec in dataframe.to_dict("records"):
        rec = {k: (None if pd.isna(v) else v) for k, v in rec.items()}
        if not rec.get("name"):
            continue
        bad = missing_fields(rec)
        if bad:
            incomplete.append(
                f"{rec['name']} (ناقص: {', '.join(LABELS.get(x, x) for x in bad)})"
            )
        else:
            ready.append(rec)

    if incomplete:
        st.warning(
            "لم تدخل هذه القواعد في الحساب لوجود بيانات ناقصة:\n\n- "
            + "\n- ".join(incomplete)
        )

    if ready:
        results, total = calculate(ready, waste / 100.0, cover)
        output = pd.DataFrame(results + [total]).rename(columns={
            "name": "النموذج",
            "count": "العدد",
            "concrete": "خرسانة مسلحة م³",
            "plain": "خرسانة عادية م³",
            "steel": "حديد كجم",
        })
        st.subheader("النتائج")
        st.dataframe(
            output.style.format({
                "خرسانة مسلحة م³": "{:.3f}",
                "خرسانة عادية م³": "{:.3f}",
                "حديد كجم": "{:.1f}",
                "العدد": "{:.0f}",
            }),
            use_container_width=True
        )
        st.download_button(
            "تحميل النتائج CSV",
            output.to_csv(index=False).encode("utf-8-sig"),
            "footing_results.csv",
            "text/csv"
        )
    else:
        st.info("أدخلي بيانات القواعد المطلوبة حتى تظهر الحسابات.")

with st.sidebar:
    st.header("الإعدادات")
    waste = st.number_input("هالك الحديد %", 0.0, 30.0, 0.0, step=0.5)
    cover = st.number_input(
        "الغطاء الخرساني (م)", 0.02, 0.15, float(COVER),
        step=0.005, format="%.3f"
    )
    st.caption("جميع عمليات القراءة محلية ومجانية، ولا تحتاج مفتاح API.")

uploaded = st.file_uploader("ارفع ملف المخطط PDF", type=["pdf"])

if uploaded is None:
    st.info("ارفعي ملف PDF للبدء.")
    st.stop()

pdf_bytes = uploaded.getvalue()
file_id = hashlib.md5(pdf_bytes).hexdigest()

if st.session_state.get("file_id") != file_id:
    st.session_state.clear()
    st.session_state["file_id"] = file_id

with st.spinner("أفحص صفحات الملف..."):
    total_pages = pdf_reader.page_count(pdf_bytes)
    if "detected_table_pages" not in st.session_state:
        st.session_state["detected_table_pages"] = pdf_reader.find_table_pages(pdf_bytes)

st.caption(f"عدد صفحات الملف: {total_pages}")

st.subheader("1. قراءة جدول القواعد")
detected = st.session_state["detected_table_pages"]
default_table_pages = detected if detected else []
table_pages = st.multiselect(
    "حددي صفحات جدول القواعد",
    options=list(range(1, total_pages + 1)),
    default=default_table_pages,
    help="إذا لم يكتشف التطبيق صفحة الجدول تلقائيًا، اختاريها يدويًا."
)

if st.button("استخراج نص جدول القواعد مجانًا", type="primary"):
    if not table_pages:
        st.error("اختاري صفحة جدول القواعد أولًا.")
    else:
        with st.spinner("أستخرج النص باستخدام PDF أو OCR..."):
            extracted = pdf_reader.extract_table_text(pdf_bytes, table_pages)
        st.session_state["table_ocr_text"] = extracted
        st.session_state["table_rows"] = pdf_reader.suggest_table_rows(extracted)

if "table_ocr_text" in st.session_state:
    with st.expander("النص المستخرج من صفحات الجدول", expanded=False):
        st.text_area(
            "راجعي النص المستخرج",
            st.session_state["table_ocr_text"],
            height=220
        )

st.info(
    "مهم: OCR مجاني، لكنه قد يخطئ في قراءة الأرقام أو ترتيب أعمدة الجدول الهندسي. "
    "راجعي المقاسات والتسليح من المخطط قبل اعتماد الحسابات."
)

st.subheader("2. جدول بيانات القواعد")
if "table_rows" not in st.session_state:
    st.session_state["table_rows"] = [
        empty_row("ق 1"),
        empty_row("ق 2"),
    ]

rows = st.session_state["table_rows"]
table_df = pd.DataFrame(rows)
for col in COLUMNS:
    if col not in table_df.columns:
        table_df[col] = None
table_df = table_df[COLUMNS]

edited_table = st.data_editor(
    table_df,
    num_rows="dynamic",
    use_container_width=True,
    key="footing_table_editor",
    column_config={
        "name": st.column_config.TextColumn("النموذج", required=True),
        "count": st.column_config.NumberColumn("العدد", min_value=0, step=1),
        "length": st.column_config.NumberColumn("الطول المسلح (م)", min_value=0.0, step=0.05, format="%.3f"),
        "width": st.column_config.NumberColumn("العرض المسلح (م)", min_value=0.0, step=0.05, format="%.3f"),
        "depth": st.column_config.NumberColumn("العمق المسلح (م)", min_value=0.0, step=0.05, format="%.3f"),
        "plain_length": st.column_config.NumberColumn("طول العادية (م)", min_value=0.0, step=0.05, format="%.3f"),
        "plain_width": st.column_config.NumberColumn("عرض العادية (م)", min_value=0.0, step=0.05, format="%.3f"),
        "plain_depth": st.column_config.NumberColumn("عمق العادية (م)", min_value=0.0, step=0.01, format="%.3f"),
        "bars_per_m": st.column_config.NumberColumn("أسياخ/م", min_value=0.0, step=1.0),
        "diameter": st.column_config.NumberColumn("قطر السيخ (مم)", min_value=0.0, step=1.0),
        "layers": st.column_config.NumberColumn("الطبقات", min_value=1.0, step=1.0),
    }
)

st.subheader("3. عدّ القواعد من صفحات اللوحة")
drawing_pages = st.multiselect(
    "اختاري صفحات توزيع القواعد",
    options=list(range(1, total_pages + 1)),
    default=[],
    help="اختاري صفحات المخطط التي تظهر فيها رموز القواعد، وليس صفحات التفاصيل المكررة."
)

names = [
    str(v).strip()
    for v in edited_table["name"].tolist()
    if pd.notna(v) and str(v).strip()
]

if names and drawing_pages:
    if st.button("عدّ رموز القواعد"):
        with st.spinner("أعدّ الرموز من النص أو OCR..."):
            per_page, word_counts = pdf_reader.count_labels_by_page(
                pdf_bytes, names, pages=drawing_pages
            )
        st.session_state["detected_counts"] = per_page
        st.session_state["detected_word_counts"] = word_counts

if "detected_counts" in st.session_state:
    count_data = st.session_state["detected_counts"]
    detected_totals = {name: 0 for name in names}
    for page_counts in count_data.values():
        for name, value in page_counts.items():
            detected_totals[name] = detected_totals.get(name, 0) + int(value)

    st.write("الأعداد المستخرجة — راجعيها مع اللوحة:")
    st.dataframe(
        pd.DataFrame(
            [{"النموذج": name, "العدد المستخرج": value}
             for name, value in detected_totals.items()]
        ),
        use_container_width=True
    )
    if st.button("نقل الأعداد المستخرجة إلى جدول القواعد"):
        updated = edited_table.copy()
        updated["count"] = updated["name"].map(detected_totals)
        st.session_state["table_rows"] = updated.to_dict("records")
        st.rerun()

st.subheader("4. الحساب")
show_calculation(edited_table, waste, cover)
