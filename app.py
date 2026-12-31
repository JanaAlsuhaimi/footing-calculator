import os

import pandas as pd
import streamlit as st

from footings import calculate, read_footings
from pdf_agent import (
    count_footings_from_pdf,
    inspect_pdf,
    render_annotated_page,
    render_page_png,
    validate_footings,
)

st.set_page_config(page_title="حاسبة القواعد", layout="wide")
st.title("حاسبة القواعد")

with st.sidebar:
    st.header("الإعدادات")
    api_key = st.text_input(
        "Gemini API Key",
        value=os.environ.get("GEMINI_API_KEY", ""),
        type="password",
        help="مفتاح مجاني من aistudio.google.com/apikey",
    )
    model_name = st.selectbox(
        "النموذج",
        options=["gemini-3.8-flash", "gemini-3.5-flash-lite"],
        index=0,
    )
    st.divider()
    use_exclude = st.checkbox("استبعاد منطقة الجدول (للعدّ النصي)", value=False)
    ex_x0, ex_x1 = st.slider("الحد الأفقي %", 0, 100, (65, 100), disabled=not use_exclude)
    ex_y0, ex_y1 = st.slider("الحد الرأسي %", 0, 100, (0, 100), disabled=not use_exclude)
    exclude_ratio = (
        (ex_x0 / 100.0, ex_y0 / 100.0, ex_x1 / 100.0, ex_y1 / 100.0)
        if use_exclude
        else None
    )

waste = st.number_input("هالك الحديد %", min_value=0.0, max_value=30.0, value=0.0)

if "footings_table" not in st.session_state:
    df = pd.DataFrame(read_footings("footings.csv"))
    df["count"] = 0.0
    st.session_state["footings_table"] = df

uploaded = st.file_uploader("ارفع ملف المخطط (PDF أو صورة)", type=["pdf", "png", "jpg", "jpeg"])

if uploaded:
    file_bytes = uploaded.getvalue()
    if uploaded.name.lower().endswith(".pdf"):
        try:
            pages = inspect_pdf(file_bytes)
        except Exception as exc:
            st.error(f"تعذر قراءة ملف PDF: {exc}")
            pages = []

        if pages:
            labels = [p["label"] for p in pages]
            col_a, col_b, col_c = st.columns([2, 2, 1])
            with col_a:
                schedule_idx = st.selectbox(
                    "صفحة جدول القواعد",
                    range(len(pages)),
                    format_func=lambda i: labels[i],
                )
            with col_b:
                plan_idx = st.selectbox(
                    "صفحة لوحة القواعد",
                    range(len(pages)),
                    format_func=lambda i: labels[i],
                )
            with col_c:
                rotation = st.selectbox("تدوير الصفحة", options=[0, 90, 180, 270], index=0)

            with st.expander("معاينة الصفحة بعد التدوير"):
                st.image(
                    render_page_png(file_bytes, plan_idx, zoom=1.2, rotate=rotation),
                    use_container_width=True,
                )

            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("اقرأ الجدول وعدّ بالذكاء الاصطناعي"):
                    from ai_reader import read_drawing

                    with st.spinner("جاري قراءة المخطط وعدّ القواعد..."):
                        try:
                            plan_png = render_page_png(
                                file_bytes, plan_idx, zoom=2.5, rotate=rotation
                            )
                            rows = read_drawing(plan_png, "image/png", api_key, model_name)
                            st.session_state["footings_table"] = pd.DataFrame(rows)
                            st.session_state.pop("annotated_preview", None)
                            st.success(f"تم استخراج وعدّ {len(rows)} نموذج قاعدة.")
                            st.warning("راجع الأعداد والأبعاد قبل الحساب.")
                        except Exception as exc:
                            st.error(f"تعذرت القراءة: {exc}")

            with c2:
                if st.button("استخرج الجدول فقط (تصفير الكونت)"):
                    from ai_reader import read_schedule

                    with st.spinner("جاري قراءة الجدول..."):
                        try:
                            schedule_png = render_page_png(
                                file_bytes, schedule_idx, zoom=2.5, rotate=rotation
                            )
                            rows = read_schedule(schedule_png, "image/png", api_key, model_name)
                            df = pd.DataFrame(rows)
                            df["count"] = 0.0
                            st.session_state["footings_table"] = df
                            st.session_state.pop("annotated_preview", None)
                            st.success(f"تم استخراج {len(rows)} قاعدة وتصفير الكونت.")
                        except Exception as exc:
                            st.error(f"تعذرت قراءة الجدول: {exc}")

            with c3:
                if st.button("عدّ نصي مباشر (Vector PDF)"):
                    current_df = st.session_state["footings_table"]
                    target_names = [
                        str(n).strip()
                        for n in current_df.get("name", []).tolist()
                        if str(n).strip()
                    ]
                    with st.spinner("جاري العدّ النصي..."):
                        try:
                            counts, hits, is_vector = count_footings_from_pdf(
                                file_bytes, plan_idx, target_names, exclude_ratio
                            )
                            if is_vector and hits:
                                updated_df = current_df.copy()
                                updated_df["count"] = updated_df["name"].apply(
                                    lambda n: float(counts.get(str(n).strip(), 0))
                                )
                                st.session_state["footings_table"] = updated_df
                                preview_png, _ = render_annotated_page(
                                    file_bytes, plan_idx, hits, exclude_ratio
                                )
                                st.session_state["annotated_preview"] = (
                                    preview_png,
                                    counts,
                                    len(hits),
                                )
                                st.success(f"تم عدّ {len(hits)} قاعدة.")
                            else:
                                st.warning("الصفحة لا تحتوي نصاً قابلاً للعدّ — استخدم زر الذكاء الاصطناعي.")
                        except Exception as exc:
                            st.error(f"خطأ أثناء العدّ: {exc}")

            if "annotated_preview" in st.session_state:
                preview_png, counts, total_hits = st.session_state["annotated_preview"]
                st.subheader(f"معاينة العدّ ({total_hits})")
                st.image(preview_png, use_container_width=True)
                st.caption(" | ".join(f"{k}: {v}" for k, v in counts.items()))
    else:
        if st.button("اقرأ الصورة وعدّ القواعد"):
            from ai_reader import read_drawing

            with st.spinner("جاري القراءة..."):
                try:
                    rows = read_drawing(file_bytes, uploaded.type, api_key, model_name)
                    st.session_state["footings_table"] = pd.DataFrame(rows)
                    st.warning("راجع الأرقام قبل الحساب.")
                except Exception as exc:
                    st.error(f"تعذرت القراءة: {exc}")

col_title, col_reset = st.columns([4, 1])
with col_title:
    st.subheader("جدول القواعد")
with col_reset:
    if st.button("تصفير الكونت"):
        st.session_state["footings_table"]["count"] = 0.0
        st.session_state.pop("annotated_preview", None)
        st.rerun()

edited = st.data_editor(
    st.session_state["footings_table"],
    num_rows="dynamic",
    use_container_width=True,
)

for w in validate_footings(edited.dropna(how="all").to_dict("records")):
    st.warning(w)

if st.button("احسب"):
    rows = edited.dropna().to_dict("records")
    results, total = calculate(rows, waste / 100)
    res_df = pd.DataFrame(results + [total])
    st.dataframe(res_df, use_container_width=True)
    st.download_button(
        "تحميل النتائج (CSV)",
        data=res_df.to_csv(index=False).encode("utf-8-sig"),
        file_name="footings_results.csv",
        mime="text/csv",
    )
