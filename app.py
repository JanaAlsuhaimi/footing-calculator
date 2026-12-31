import os

import pandas as pd
import streamlit as st

from footings import calculate, read_footings
from pdf_agent import (
    count_footings_from_pdf,
    crop_png_by_ratio,
    draw_crop_preview,
    inspect_pdf,
    render_annotated_page,
    render_page_png,
    validate_footings,
)

COLUMNS = [
    "name", "count", "length", "width", "depth",
    "plain_length", "plain_width", "bars_per_m", "layers",
]

COL_LABELS = {
    "ar": {
        "name": "الاسم",
        "count": "العدد",
        "length": "الطول (م)",
        "width": "العرض (م)",
        "depth": "الارتفاع (م)",
        "plain_length": "طول العادية (م)",
        "plain_width": "عرض العادية (م)",
        "bars_per_m": "أسياخ/م",
        "layers": "الطبقات",
    },
    "en": {
        "name": "Name",
        "count": "Count",
        "length": "Length (m)",
        "width": "Width (m)",
        "depth": "Depth (m)",
        "plain_length": "Plain Length (m)",
        "plain_width": "Plain Width (m)",
        "bars_per_m": "Bars/m",
        "layers": "Layers",
    },
}

RESULT_LABELS = {
    "ar": {
        "name": "الاسم",
        "count": "العدد",
        "concrete": "مسلحة (م³)",
        "plain": "عادية (م³)",
        "steel": "الحديد (كجم)",
    },
    "en": {
        "name": "Name",
        "count": "Count",
        "concrete": "RC Concrete (m³)",
        "plain": "PC Concrete (m³)",
        "steel": "Steel (kg)",
    },
}

st.set_page_config(page_title="حاسبة القواعد", layout="wide")
st.title("حاسبة القواعد")

with st.sidebar:
    st.header("الإعدادات")
    lang_choice = st.radio(
        "لغة عناوين الجدول / Table Language",
        options=["العربية", "English"],
        horizontal=True,
    )
    lang = "ar" if lang_choice == "العربية" else "en"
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
    if st.button("تحميل جدول تجريبي (CSV)"):
        df = pd.DataFrame(read_footings("footings.csv"))
        df["count"] = 0.0
        st.session_state["footings_table"] = df
        st.session_state.pop("annotated_preview", None)
        st.rerun()

lbl = COL_LABELS[lang]
input_col_config = {
    "name": st.column_config.TextColumn(lbl["name"]),
    "count": st.column_config.NumberColumn(lbl["count"], format="%d"),
    "length": st.column_config.NumberColumn(lbl["length"], format="%.2f"),
    "width": st.column_config.NumberColumn(lbl["width"], format="%.2f"),
    "depth": st.column_config.NumberColumn(lbl["depth"], format="%.2f"),
    "plain_length": st.column_config.NumberColumn(lbl["plain_length"], format="%.2f"),
    "plain_width": st.column_config.NumberColumn(lbl["plain_width"], format="%.2f"),
    "bars_per_m": st.column_config.NumberColumn(lbl["bars_per_m"], format="%.1f"),
    "layers": st.column_config.NumberColumn(lbl["layers"], format="%d"),
}

waste = st.number_input("هالك الحديد %", min_value=0.0, max_value=30.0, value=0.0)

if "footings_table" not in st.session_state:
    st.session_state["footings_table"] = pd.DataFrame(columns=COLUMNS)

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
            same_page = st.checkbox("الجدول واللوحة في نفس الصفحة", value=True)

            if same_page:
                c_p, c_r = st.columns([3, 1])
                with c_p:
                    plan_idx = st.selectbox(
                        "صفحة القواعد",
                        range(len(pages)),
                        format_func=lambda i: labels[i],
                    )
                    schedule_idx = plan_idx
                with c_r:
                    rotation = st.selectbox("تدوير الصفحة", options=[0, 90, 180, 270], index=3)
            else:
                c_a, c_b, c_r = st.columns([2, 2, 1])
                with c_a:
                    schedule_idx = st.selectbox(
                        "صفحة جدول القواعد",
                        range(len(pages)),
                        format_func=lambda i: labels[i],
                    )
                with c_b:
                    plan_idx = st.selectbox(
                        "صفحة لوحة القواعد",
                        range(len(pages)),
                        format_func=lambda i: labels[i],
                    )
                with c_r:
                    rotation = st.selectbox("تدوير الصفحة", options=[0, 90, 180, 270], index=3)

            use_crop = st.checkbox("قصّ الجدول واللوحة منفصلين (موصى به)", value=True)
            schedule_box = (0.0, 0.0, 1.0, 1.0)
            plan_box = (0.0, 0.0, 1.0, 1.0)

            if use_crop:
                s_col, p_col = st.columns(2)
                with s_col:
                    st.caption("🟩 منطقة الجدول")
                    sx0, sx1 = st.slider("الجدول أفقي %", 0, 100, (66, 94))
                    sy0, sy1 = st.slider("الجدول رأسي %", 0, 100, (55, 86))
                    schedule_box = (sx0 / 100.0, sy0 / 100.0, sx1 / 100.0, sy1 / 100.0)
                with p_col:
                    st.caption("🟦 منطقة اللوحة")
                    px0, px1 = st.slider("اللوحة أفقي %", 0, 100, (12, 60))
                    py0, py1 = st.slider("اللوحة رأسي %", 0, 100, (25, 72))
                    plan_box = (px0 / 100.0, py0 / 100.0, px1 / 100.0, py1 / 100.0)

            with st.expander("معاينة الصفحة ومربعات القصّ", expanded=True):
                preview_base = render_page_png(file_bytes, plan_idx, zoom=1.2, rotate=rotation)
                if same_page and use_crop:
                    preview_img = draw_crop_preview(preview_base, schedule_box, plan_box)
                elif use_crop:
                    preview_img = draw_crop_preview(preview_base, None, plan_box)
                else:
                    preview_img = preview_base
                st.image(preview_img, use_container_width=True)

            if st.button("قراءة الجدول وعدّ القواعد تلقائياً", type="primary"):
                from ai_reader import count_footings_with_ai, read_schedule

                with st.spinner("جاري قراءة الجدول وعدّ القواعد..."):
                    try:
                        sched_full = render_page_png(file_bytes, schedule_idx, zoom=3.0, rotate=rotation)
                        sched_png = crop_png_by_ratio(sched_full, schedule_box) if use_crop else sched_full
                        rows = read_schedule(sched_png, "image/png", api_key, model_name)
                        df = pd.DataFrame(rows)
                        target_names = [str(n).strip() for n in df["name"].tolist() if str(n).strip()]

                        plan_full = (
                            sched_full
                            if schedule_idx == plan_idx
                            else render_page_png(file_bytes, plan_idx, zoom=3.0, rotate=rotation)
                        )
                        plan_png = crop_png_by_ratio(plan_full, plan_box) if use_crop else plan_full
                        counts = count_footings_with_ai(
                            plan_png, "image/png", target_names, api_key, model_name
                        )
                        df["count"] = df["name"].apply(lambda n: float(counts.get(str(n).strip(), 0)))
                        st.session_state["footings_table"] = df
                        st.session_state.pop("annotated_preview", None)
                        st.success(f"تم استخراج {len(df)} نموذج قاعدة وعدّها ({int(df['count'].sum())} قاعدة).")
                        st.warning("راجع الأبعاد والتسليح (أسياخ/م) والأعداد قبل الحساب.")
                    except Exception as exc:
                        st.error(f"تعذرت القراءة: {exc}")

            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button("1) الجدول فقط"):
                    from ai_reader import read_schedule

                    with st.spinner("جاري قراءة الجدول..."):
                        try:
                            full_png = render_page_png(file_bytes, schedule_idx, zoom=3.0, rotate=rotation)
                            sched_png = crop_png_by_ratio(full_png, schedule_box) if use_crop else full_png
                            rows = read_schedule(sched_png, "image/png", api_key, model_name)
                            df = pd.DataFrame(rows)
                            df["count"] = 0.0
                            st.session_state["footings_table"] = df
                            st.session_state.pop("annotated_preview", None)
                            st.success(f"تم استخراج {len(rows)} نموذج قاعدة وتصفير الكونت.")
                        except Exception as exc:
                            st.error(f"تعذرت قراءة الجدول: {exc}")

            with b2:
                if st.button("2) العدّ فقط (بالذكاء)"):
                    from ai_reader import count_footings_with_ai

                    current_df = st.session_state["footings_table"]
                    target_names = [
                        str(n).strip()
                        for n in current_df.get("name", []).tolist()
                        if str(n).strip()
                    ]
                    if not target_names:
                        st.warning("اقرأ الجدول أولاً أو أضف أسماء القواعد.")
                    else:
                        with st.spinner("جاري العدّ..."):
                            try:
                                full_png = render_page_png(file_bytes, plan_idx, zoom=3.0, rotate=rotation)
                                plan_png = crop_png_by_ratio(full_png, plan_box) if use_crop else full_png
                                counts = count_footings_with_ai(
                                    plan_png, "image/png", target_names, api_key, model_name
                                )
                                updated_df = current_df.copy()
                                updated_df["count"] = updated_df["name"].apply(
                                    lambda n: float(counts.get(str(n).strip(), 0))
                                )
                                st.session_state["footings_table"] = updated_df
                                st.success("تم العدّ — راجع الأعداد قبل الحساب.")
                            except Exception as exc:
                                st.error(f"تعذر العدّ: {exc}")

            with b3:
                if st.button("عدّ نصي (Vector PDF)"):
                    current_df = st.session_state["footings_table"]
                    target_names = [
                        str(n).strip()
                        for n in current_df.get("name", []).tolist()
                        if str(n).strip()
                    ]
                    with st.spinner("جاري العدّ النصي..."):
                        try:
                            counts, hits, is_vector = count_footings_from_pdf(
                                file_bytes, plan_idx, target_names, schedule_box if use_crop else None
                            )
                            if is_vector and hits:
                                updated_df = current_df.copy()
                                updated_df["count"] = updated_df["name"].apply(
                                    lambda n: float(counts.get(str(n).strip(), 0))
                                )
                                st.session_state["footings_table"] = updated_df
                                preview_png, _ = render_annotated_page(
                                    file_bytes, plan_idx, hits, schedule_box if use_crop else None
                                )
                                st.session_state["annotated_preview"] = (
                                    preview_png,
                                    counts,
                                    len(hits),
                                )
                                st.success(f"تم عدّ {len(hits)} قاعدة.")
                            else:
                                st.warning("الصفحة لا تحتوي نصاً قابلاً للعدّ — استخدم العدّ بالذكاء الاصطناعي.")
                        except Exception as exc:
                            st.error(f"خطأ أثناء العدّ: {exc}")

            if "annotated_preview" in st.session_state:
                preview_png, counts, total_hits = st.session_state["annotated_preview"]
                st.subheader(f"معاينة العدّ ({total_hits})")
                st.image(preview_png, use_container_width=True)
                st.caption(" | ".join(f"{k}: {v}" for k, v in counts.items()))
    else:
        if st.button("اقرأ الصورة وعدّ القواعد", type="primary"):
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
        if not st.session_state["footings_table"].empty:
            st.session_state["footings_table"]["count"] = 0.0
        st.session_state.pop("annotated_preview", None)
        st.rerun()

edited = st.data_editor(
    st.session_state["footings_table"],
    column_config=input_col_config,
    num_rows="dynamic",
    use_container_width=True,
)

rows_for_check = edited.dropna(how="all").to_dict("records")
for w in validate_footings(rows_for_check):
    st.warning(w)

if st.button("احسب"):
    rows = edited.dropna().to_dict("records")
    if not rows:
        st.warning("الجدول فارغ — اقرأ المخطط أولاً أو أضف القواعد يدوياً.")
    else:
        results, total = calculate(rows, waste / 100)
        res_df = pd.DataFrame(results + [total]).rename(columns=RESULT_LABELS[lang])
        st.subheader("النتائج")
        st.dataframe(res_df, use_container_width=True)
        st.download_button(
            "تحميل النتائج (CSV)",
            data=res_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="footings_results.csv",
            mime="text/csv",
        )
