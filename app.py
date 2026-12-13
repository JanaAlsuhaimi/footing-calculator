# حاسبة القواعد: ترفع ملف PDF للمخطط وهي تقرأ الجدول وتعد القواعد وتحسب.
# شغلها بـ:  streamlit run app.py
import hashlib
import os

import pandas as pd
import streamlit as st

import pdf_reader
from footings import calculate, missing_fields, COVER

st.set_page_config(page_title="حاسبة القواعد", layout="wide")
st.markdown("<style>.stApp{direction:rtl;text-align:right}</style>", unsafe_allow_html=True)
st.title("حاسبة القواعد")
st.caption("ارفع ملف الـPDF وخلّ التطبيق يقرأ جدول القواعد ويعدّها ويحسب الخرسانة والحديد.")

COLUMNS = ["name", "count", "length", "width", "depth", "plain_length",
           "plain_width", "plain_depth", "bars_per_m", "diameter", "layers"]
LABELS = {"name": "النموذج", "count": "العدد", "length": "الطول", "width": "العرض",
          "depth": "العمق", "plain_length": "طول عادية", "plain_width": "عرض عادية",
          "plain_depth": "عمق عادية", "bars_per_m": "أسياخ/م", "diameter": "القطر",
          "layers": "الطبقات", "source": "مصدر العدد"}

# ------------------------------------------------------------------ الإعدادات
with st.sidebar:
    st.header("الإعدادات")
    mode = st.radio("طريقة الإدخال", ["قراءة تلقائية من PDF (يحتاج مفتاح)", "إدخال يدوي (بدون مفتاح)"])
    manual = mode.startswith("إدخال يدوي")
    waste = st.number_input("هالك الحديد %", 0.0, 30.0, 0.0)
    cover = st.number_input("الغطاء الخرساني (م)", 0.02, 0.15, COVER, step=0.005, format="%.3f")
    use_ai_count = False
    api_key = ""
    if not manual:
        use_ai_count = st.checkbox(
            "لو اللوحة صورة بدون نص: قدّر العدد بالذكاء الاصطناعي", value=True,
            help="التقدير بالعين أقل دقة من العد من النص، راجعه دائما.")
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            try:
                api_key = st.secrets.get("ANTHROPIC_API_KEY", "")
            except Exception:
                api_key = ""
        if not api_key:
            api_key = st.text_input("مفتاح Anthropic API", type="password")


def get_client():
    import anthropic
    return anthropic.Anthropic(api_key=api_key)


def show_results(edited):
    """يحسب من الجدول ويعرض النتائج. يستعمله الوضعان (تلقائي ويدوي)."""
    ready, incomplete = [], []
    for rec in edited.to_dict("records"):
        rec = {k: (None if pd.isna(v) else v) for k, v in rec.items()}
        if not rec.get("name"):
            continue
        bad = missing_fields(rec)
        if bad:
            incomplete.append(f"{rec['name']} (ناقص: {', '.join(LABELS[b] for b in bad)})")
        else:
            ready.append(rec)

    if incomplete:
        st.warning("هذه القواعد ما دخلت في الحساب لأن فيها قيم ناقصة (مثل \"من الرسم\" في الجدول). "
                   "عبّي القيم في الجدول فوق:\n\n- " + "\n- ".join(incomplete))

    if ready:
        results, total = calculate(ready, waste / 100, cover)
        out = pd.DataFrame(results + [total]).rename(columns={
            "name": "النموذج", "count": "العدد", "concrete": "خرسانة مسلحة م³",
            "plain": "خرسانة عادية م³", "steel": "حديد كجم"})
        st.subheader("النتائج")
        st.dataframe(out.style.format({"خرسانة مسلحة م³": "{:.2f}", "خرسانة عادية م³": "{:.2f}",
                                       "حديد كجم": "{:.0f}", "العدد": "{:.0f}"}),
                     )
        st.download_button("تحميل النتائج (CSV)", out.to_csv(index=False).encode("utf-8-sig"),
                           "footing_results.csv", "text/csv")


# ------------------------------------------------------------------ الوضع اليدوي
if manual:
    st.subheader("أدخل جدول القواعد بنفسك")
    st.caption("اكتب كل نموذج في صف: الاسم والعدد والمقاسات بالمتر. الصفوف الفاضية تتجاهل. "
               "تقدر تضيف صفوف بزر + أسفل الجدول.")
    blank = pd.DataFrame({
        "name": [""] * 8, "count": [None] * 8, "length": [None] * 8, "width": [None] * 8,
        "depth": [None] * 8, "plain_length": [None] * 8, "plain_width": [None] * 8,
        "plain_depth": [0.10] * 8, "bars_per_m": [None] * 8, "diameter": [14.0] * 8,
        "layers": [1.0] * 8})
    for col in COLUMNS[1:]:
        blank[col] = blank[col].astype(float)
    edited = st.data_editor(
        blank, num_rows="dynamic", key="manual_editor",
        column_config={k: st.column_config.Column(v) for k, v in LABELS.items() if k != "source"})
    show_results(edited)
    st.stop()


# ------------------------------------------------------------------ رفع الملف
uploaded = st.file_uploader("ملف المخطط (PDF)", type=["pdf"])
if not uploaded:
    st.info("ارفع ملف PDF للبدء.")
    st.stop()

pdf_bytes = uploaded.getvalue()
file_id = hashlib.md5(pdf_bytes).hexdigest()
if st.session_state.get("file_id") != file_id:
    st.session_state.clear()          # ملف جديد: نبدأ من الصفر
    st.session_state["file_id"] = file_id

with st.spinner("أفحص صفحات الملف..."):
    n_pages = pdf_reader.page_count(pdf_bytes)
    if "table_pages" not in st.session_state:
        st.session_state["table_pages"] = pdf_reader.find_table_pages(pdf_bytes)

detected = st.session_state["table_pages"]
table_pages = st.multiselect(
    "صفحات جدول القواعد", list(range(1, n_pages + 1)), default=detected,
    help="يكتشفها التطبيق من النص. لو ما اكتشفها (ملف مصور) اخترها بنفسك.")

# ------------------------------------------------------------------ التحليل
if st.button("حلّل الملف", type="primary"):
    if not table_pages:
        st.error("اختر صفحة جدول القواعد أولا.")
        st.stop()
    if not api_key:
        st.error("أدخل مفتاح Anthropic API في الشريط الجانبي.")
        st.stop()
    try:
        client = get_client()
        with st.spinner("أقرأ جدول القواعد..."):
            rows = pdf_reader.read_table_ai(client, pdf_bytes, table_pages)
        if not rows:
            st.error("ما قدرت أستخرج أي صف من الجدول.")
            st.stop()

        names = [r["name"] for r in rows]
        other_pages = [p for p in range(1, n_pages + 1) if p not in table_pages]
        per_page, words = {}, {}
        with st.spinner("أعد القواعد في اللوحات..."):
            for p in other_pages:
                per_page[p], words[p] = pdf_reader.count_labels_text(pdf_bytes, names, [p])

        st.session_state.update(rows=rows, per_page=per_page, words=words,
                                ai_counts={}, version=0, selected=None)
    except Exception as e:
        st.error(f"صار خطأ أثناء التحليل: {e}")
        st.stop()

if "rows" not in st.session_state:
    st.stop()

# ------------------------------------------------------------------ اختيار صفحات اللوحة
rows = st.session_state["rows"]
per_page = st.session_state["per_page"]
words = st.session_state["words"]
names = [r["name"] for r in rows]

page_totals = {p: sum(c.values()) for p, c in per_page.items()}
if page_totals:
    st.subheader("أين لقيت القواعد؟")
    st.dataframe(
        pd.DataFrame(per_page).T.rename_axis("الصفحة").assign(المجموع=pd.Series(page_totals)),
        )

best = [max(page_totals, key=page_totals.get)] if page_totals and max(page_totals.values()) > 0 else []
plan_pages = st.multiselect(
    "صفحات لوحة القواعد (اللي يتعد منها)", list(per_page), default=best,
    help="اختر صفحة لوحة القواعد فقط. الصفحات الثانية (تفاصيل، مقاطع) ممكن تكرر نفس الرموز وتزود العدد.")

# تحديث عمود العدد لما تتغير الصفحات
if st.session_state.get("selected") != plan_pages:
    counts = {n: 0 for n in names}
    sources = {n: "نص PDF" for n in names}
    for p in plan_pages:
        for n, c in per_page[p].items():
            counts[n] += c
        if words[p] == 0 and use_ai_count and api_key:        # صفحة مصورة بدون نص
            if p not in st.session_state["ai_counts"]:
                with st.spinner(f"أقدّر العدد من صورة الصفحة {p}..."):
                    st.session_state["ai_counts"][p] = pdf_reader.count_labels_ai(
                        get_client(), pdf_bytes, names, [p])
            for n, c in st.session_state["ai_counts"][p].items():
                counts[n] += c
            sources = {n: "تقدير AI (راجعه)" for n in names}
    st.session_state["counts"] = counts
    st.session_state["sources"] = sources
    st.session_state["selected"] = list(plan_pages)
    st.session_state["version"] += 1

if plan_pages and all(words[p] == 0 for p in plan_pages) and not use_ai_count:
    st.warning("الصفحة المختارة مصورة بدون نص، فما أقدر أعد منها. أدخل الأعداد يدويا.")

table = pd.DataFrame(rows)[COLUMNS]
table["count"] = table["name"].map(st.session_state["counts"])
table["source"] = table["name"].map(st.session_state["sources"])

if (table["count"] == 0).any():
    zero = "، ".join(table.loc[table["count"] == 0, "name"])
    st.warning(f"ما لقيت هذه القواعد في اللوحة (العدد صفر): {zero}. "
               "ممكن رمزها في اللوحة مكتوب بشكل مختلف عن الجدول، أو ما تُستخدم. عدّل العدد يدويا لو لزم.")

# ------------------------------------------------------------------ الجدول القابل للتعديل
st.subheader("راجع الأرقام (تقدر تعدلها)")
edited = st.data_editor(
    table, num_rows="dynamic",
    key=f"editor_{st.session_state['version']}",
    column_config={**{k: st.column_config.Column(v) for k, v in LABELS.items()},
                   "source": st.column_config.Column("مصدر العدد", disabled=True)})

show_results(edited)
