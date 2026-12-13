# هنا كل الحسابات. بقية الملفات تستدعيها من هنا.
import csv
import math

COVER = 0.075        # الغطاء الخرساني بالمتر (الافتراضي)
PLAIN_DEPTH = 0.10   # سمك الخرسانة العادية الافتراضي
BAR_DIAMETER = 14    # قطر السيخ الافتراضي بالملم

# الأعمدة اللازمة لحساب أي قاعدة
REQUIRED = ["count", "length", "width", "depth", "plain_length",
            "plain_width", "bars_per_m"]


def _parse_optional_float(val):
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        num = float(s)
        return None if math.isnan(num) else num
    except ValueError:
        return None


def read_footings(path):
    """يقرأ ملف CSV ويرجع قائمة، كل عنصر فيها قاعدة (dict)."""
    footings = []
    with open(path, encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            cleaned = {}
            for key, val in row.items():
                if key is None:
                    continue
                if key == "name":
                    cleaned[key] = (val or "").strip()
                else:
                    cleaned[key] = _parse_optional_float(val)
            footings.append(cleaned)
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
    net_dist = max(0.0, float(distance) - 2 * float(cover))
    if net_dist == 0.0 or float(bars_per_m) <= 0:
        return 0
    spaces = net_dist * float(bars_per_m)
    return math.ceil(round(spaces, 4)) + 1


def steel_weight(f, cover=COVER):
    """وزن حديد قاعدة واحدة بالكيلو. القطر وعدد الطبقات يقرآن من الصف لو موجودين."""
    diameter = f.get("diameter") or BAR_DIAMETER
    layers = f.get("layers") or 1

    length = float(f["length"])
    width = float(f["width"])
    depth = float(f["depth"])
    bars_per_m = float(f["bars_per_m"])

    leg = max(0.0, depth - 2 * cover)  # رجوع السيخ لفوق
    long_bar = max(0.0, length - 2 * cover) + 2 * leg
    short_bar = max(0.0, width - 2 * cover) + 2 * leg

    total_meters = (
        bars_count(width, bars_per_m, cover) * long_bar
        + bars_count(length, bars_per_m, cover) * short_bar
    )

    kg_per_meter = (float(diameter) ** 2) / 162.0
    return total_meters * kg_per_meter * float(layers)


def calculate(footings, waste=0.0, cover=COVER):
    """يرجع (سطور النتائج, سطر الإجمالي). الهالك كسر: 0.05 يعني 5%."""
    results = []
    for f in footings:
        n = int(f["count"])
        plain_depth = f.get("plain_depth")
        if plain_depth is None:
            plain_depth = PLAIN_DEPTH
        results.append({
            "name": f["name"],
            "count": n,
            "concrete": float(f["length"]) * float(f["width"]) * float(f["depth"]) * n,
            "plain": float(f["plain_length"]) * float(f["plain_width"]) * float(plain_depth) * n,
            "steel": steel_weight(f, cover) * n * (1 + float(waste)),
        })

    total = {"name": "الإجمالي"}
    for key in ["count", "concrete", "plain", "steel"]:
        total[key] = sum(r[key] for r in results)
    return results, total
