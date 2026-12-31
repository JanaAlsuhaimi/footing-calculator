import os

import pandas as pd
import streamlit as st

from footings import calculate, read_footings

st.set_page_config(page_title="حاسبة القواعد", layout="wide")
st.title("حاسبة القواعد")

with st.sidebar:
    st.header("إعدادات القراءة المجانية")
    api_key = st.text_input(
        "مفتاح Gemini API (مجاني)",
        value=os.environ.get("GEMINI_API_KEY", ""),
        type="password",
        help="احصل عليه مجاناً بدون بطاقة من aistudio.google.com/apikey",
    )
    model_name = st.selectbox(
        "النموذج",
        options=["gemini-3.8-flash", "gemini-3.5-flash-lite"],
        index=0,
        help="إذا وصلت للحد اليومي على gemini-3.8-flash جرّب gemini-3.5-flash-lite",
    )

waste = st.number_input("هالك الحديد %", min_value=0.0, max_value=30.0, value=0.0)

table = pd.DataFrame(read_footings("footings.csv"))

uploaded = st.file_uploader(
    "ملف المخطط - صورة أو PDF (اختياري)",
    type=["png", "jpg", "jpeg", "pdf"],
)

if uploaded and st.button("اقرأ المخطط"):
    from ai_reader import read_drawing  # نستورده فقط عند الحاجة

    mime_type = uploaded.type
    if uploaded.name.lower().endswith(".pdf"):
        mime_type = "application/pdf"

    with st.spinner("جاري قراءة المخطط واستخراج القواعد..."):
        try:
            st.session_state["from_ai"] = read_drawing(
                uploaded.getvalue(),
                mime_type,
                api_key=api_key,
                model=model_name,
            )
            st.success("تم استخراج القواعد بنجاح.")
        except Exception as exc:
            st.error(f"تعذرت قراءة المخطط: {exc}")

if "from_ai" in st.session_state:
    table = pd.DataFrame(st.session_state["from_ai"])
    st.warning("راجع كل رقم قبل الحساب، القراءة الآلية ممكن تغلط.")

edited = st.data_editor(table, num_rows="dynamic", use_container_width=True)

if st.button("احسب"):
    rows = edited.dropna().to_dict("records")
    results, total = calculate(rows, waste / 100)
    st.dataframe(pd.DataFrame(results + [total]), use_container_width=True)
                 
