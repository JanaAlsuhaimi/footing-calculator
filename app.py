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


def show_results(edited, skip_empty_count=False):
    """يحسب من الجدول ويعرض النتائج. يستعمله الوضعان (تلقائي ويدوي)."""
    ready, incomplete = [], []
    for rec in edited.to_dict("records"):
        rec = {k: (None if pd.isna(v) else v) for k, v in rec.items()}
        if not rec.get("name"):
            continue
        if skip_empty_count and rec.get("count") is None:
            continue                      # ما انكتب لها عدد: نتجاهلها بدون تنبيه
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
    st.subheader("اكتب عدد كل قاعدة فقط")
    st.caption("المقاسات جاهزة من جدول القواعد. اكتب العدد في عمود \"العدد\" والحساب يتحدث لحاله. "
               "القواعد اللي ما كتبت لها عدد تتجاهل. لو مقاسات مشروعك تختلف، عدّلها في الجدول.")
    # الاسم، الطول، العرض، العمق، طول عادية، عرض عادية، أسياخ/م، الطبقات
    DEFAULTS = [
        ("ق ر", 1.00, 1.00, 0.30, 1.20, 1.20, 5, 1),
        ("ق /", 1.20, 1.00, 0.40, 1.40, 1.20, 5, 1),
        ("ق /١", 1.40, 1.20, 0.40, 1.60, 1.40, 5, 1),
        ("ق ١", 1.60, 1.30, 0.45, 1.80, 1.50, 6, 1),
        ("ق ٢", 1.80, 1.40, 0.45, 2.00, 1.60, 6, 1),
        ("ق ٣", 2.00, 1.50, 0.50, 2.20, 1.70, 6, 1),
        ("ق ٤", 2.15, 1.55, 0.50, 2.35, 1.75, 6, 1),
        ("ق ٥", 2.35, 1.65, 0.55, 2.55, 1.85, 7, 1),
        ("ق ٦", 2.50, 1.70, 0.55, 2.70, 1.90, 7, 1),
        ("ق م", 2.30, 2.20, 0.40, 2.50, 2.40, 5, 2),   # في الجدول "من الرسم": راجع مقاسها
    ]
    blank = pd.DataFrame(
        [dict(name=n, count=None, length=l, width=w, depth=d, plain_length=pl,
              plain_width=pw, plain_depth=0.10, bars_per_m=b, diameter=14.0, layers=ly)
         for n, l, w, d, pl, pw, b, ly in DEFAULTS])[COLUMNS]
    blank["count"] = blank["count"].astype(float)
    names = list(blank["name"])

    # عد القواعد من نص الـPDF (مجاني، بدون ذكاء اصطناعي)
    up = st.file_uploader("ارفع الـPDF لعدّ القواعد تلقائيا (اختياري ومجاني)", type=["pdf"], key="manual_pdf")
    ver = 0
    if up:
        data = up.getvalue()
        fid = hashlib.md5(data).hexdigest()
        if st.session_state.get("m_fid") != fid:
            with st.spinner("أعدّ القواعد في صفحات الملف..."):
                per_page, words = pdf_reader.count_labels_by_page(data, names)
            st.session_state.update(m_fid=fid, m_per=per_page, m_words=words, m_sel=None, m_ver=0)
        per_page, words = st.session_state["m_per"], st.session_state["m_words"]

        if sum(words.values()) == 0:
            st.warning("الملف ما فيه نص أقدر أقرأه (الكتابة مرسومة كخطوط)، فما أقدر أعدّ منه. اكتب الأعداد بنفسك.")
        else:
            totals = {p: sum(c.values()) for p, c in per_page.items()}
            hits = {p: c for p, c in per_page.items() if totals[p] > 0}
            if not hits:
                st.warning("ما لقيت أي رمز قاعدة في نص الملف. ممكن الرموز مكتوبة بشكل مختلف عن أسماء الجدول. اكتب الأعداد بنفسك.")
            else:
                st.markdown("**أين لقيت القواعد؟**")
                st.dataframe(pd.DataFrame(hits).T.rename_axis("الصفحة").assign(المجموع=pd.Series(totals)))
                best = [max(hits, key=lambda p: totals[p])]
                sel = st.multiselect("صفحات لوحة القواعد (اللي يتعد منها)", list(hits), default=best,
                                     help="اختر صفحة لوحة القواعد فقط، لأن صفحات التفاصيل تكرر نفس الرموز.")
                if st.session_state.get("m_sel") != sel:
                    st.session_state["m_sel"] = list(sel)
                    st.session_state["m_ver"] += 1
                ver = st.session_state["m_ver"]
                for i, n in enumerate(names):
                    c = sum(per_page[p][n] for p in sel)
                    blank.loc[i, "count"] = float(c) if c else None
                st.caption("الأعداد تحت جاءت من نص الملف. راجعها مع اللوحة وعدّلها لو لزم.")

    edited = st.data_editor(
        blank, num_rows="dynamic", key=f"manual_editor_{ver}",
        column_config={k: st.column_config.Column(v) for k, v in LABELS.items() if k != "source"})
    show_results(edited, skip_empty_count=True)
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
