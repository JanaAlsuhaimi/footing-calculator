# النسخة الثانية: صفحة في المتصفح. شغلها بـ:  streamlit run app.py
import pandas as pd
import streamlit as st

from footings import read_footings, calculate

st.title("حاسبة القواعد")

waste = st.number_input("هالك الحديد %", min_value=0.0, max_value=30.0, value=0.0)

# جدول تقدر تعدل فيه وتضيف صفوف
table = pd.DataFrame(read_footings("footings.csv"))

uploaded = st.file_uploader("صورة المخطط (اختياري)", type=["png", "jpg", "jpeg"])
if uploaded and st.button("اقرأ المخطط"):
    from ai_reader import read_drawing   # نستورده فقط عند الحاجة
    st.session_state["from_ai"] = read_drawing(uploaded.getvalue(), uploaded.type)

if "from_ai" in st.session_state:
    table = pd.DataFrame(st.session_state["from_ai"])
    st.warning("راجع كل رقم قبل الحساب، القراءة ممكن تغلط.")

edited = st.data_editor(table, num_rows="dynamic")

if st.button("احسب"):
    rows = edited.dropna().to_dict("records")
    results, total = calculate(rows, waste / 100)
    st.dataframe(pd.DataFrame(results + [total]))
