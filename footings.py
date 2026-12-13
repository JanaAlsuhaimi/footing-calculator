# هنا كل الحسابات. بقية الملفات تستدعيها من هنا.
import csv
import math

COVER = 0.075        # الغطاء الخرساني بالمتر (الافتراضي)
PLAIN_DEPTH = 0.10   # سمك الخرسانة العادية الافتراضي
BAR_DIAMETER = 14    # قطر السيخ الافتراضي بالملم

# الأعمدة اللازمة لحساب أي قاعدة
REQUIRED = ["count", "length", "width", "depth", "plain_length",
            "plain_width", "bars_per_m"]


def read_footings(path):
    """يقرأ ملف CSV ويرجع قائمة، كل عنصر فيها قاعدة (dict)."""
    footings = []
    with open(path, encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            for key in row:
                if key != "name":
                    row[key] = float(row[key])
            footings.append(row)
    return footings


def missing_fields(f):
    """أسماء الأعمدة الناقصة في قاعدة (فاضية أو غير رقمية)."""
    bad = []
    for key in REQUIRED:
        v = f.get(key)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            bad.append(key)
    return bad


def bars_count(distance, bars_per_m, cover=COVER):
    """عدد الأسياخ الموزعة على مسافة معينة."""
    spaces = (distance - 2 * cover) * bars_per_m
    return math.ceil(round(spaces, 4)) + 1


def steel_weight(f, cover=COVER):
    """وزن حديد قاعدة واحدة بالكيلو. القطر وعدد الطبقات يقرآن من الصف لو موجودين."""
    diameter = f.get("diameter") or BAR_DIAMETER
    layers = f.get("layers") or 1

    leg = f["depth"] - 2 * cover                  # رجوع السيخ لفوق
    long_bar = f["length"] - 2 * cover + 2 * leg
    short_bar = f["width"] - 2 * cover + 2 * leg

    total_meters = (bars_count(f["width"], f["bars_per_m"], cover) * long_bar
                    + bars_count(f["length"], f["bars_per_m"], cover) * short_bar)

    kg_per_meter = diameter ** 2 / 162
    return total_meters * kg_per_meter * layers


def calculate(footings, waste=0.0, cover=COVER):
    """يرجع (سطور النتائج, سطر الإجمالي). الهالك كسر: 0.05 يعني 5%."""
    results = []
    for f in footings:
        n = f["count"]
        plain_depth = f.get("plain_depth") or PLAIN_DEPTH
        results.append({
            "name": f["name"],
            "count": int(n),
            "concrete": f["length"] * f["width"] * f["depth"] * n,
            "plain": f["plain_length"] * f["plain_width"] * plain_depth * n,
            "steel": steel_weight(f, cover) * n * (1 + waste),
        })

    total = {"name": "الإجمالي"}
    for key in ["count", "concrete", "plain", "steel"]:
        total[key] = sum(r[key] for r in results)
    return results, total
