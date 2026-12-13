# هنا كل الحسابات. بقية الملفات تستدعيها من هنا.
import csv
import math

COVER = 0.075        # الغطاء الخرساني بالمتر
PLAIN_DEPTH = 0.10   # سمك الخرسانة العادية
BAR_DIAMETER = 14    # قطر السيخ بالملم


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


def bars_count(distance, bars_per_m):
    """عدد الأسياخ الموزعة على مسافة معينة."""
    spaces = (distance - 2 * COVER) * bars_per_m
    return math.ceil(round(spaces, 4)) + 1


def steel_weight(f):
    """وزن حديد قاعدة واحدة بالكيلو."""
    leg = f["depth"] - 2 * COVER                  # رجوع السيخ لفوق
    long_bar = f["length"] - 2 * COVER + 2 * leg
    short_bar = f["width"] - 2 * COVER + 2 * leg

    total_meters = (bars_count(f["width"], f["bars_per_m"]) * long_bar
                    + bars_count(f["length"], f["bars_per_m"]) * short_bar)

    kg_per_meter = BAR_DIAMETER ** 2 / 162
    return total_meters * kg_per_meter * f["layers"]


def calculate(footings, waste=0.0):
    """يرجع (سطور النتائج, سطر الإجمالي). الهالك كسر: 0.05 يعني 5%."""
    results = []
    for f in footings:
        n = f["count"]
        results.append({
            "name": f["name"],
            "count": int(n),
            "concrete": f["length"] * f["width"] * f["depth"] * n,
            "plain": f["plain_length"] * f["plain_width"] * PLAIN_DEPTH * n,
            "steel": steel_weight(f) * n * (1 + waste),
        })

    total = {"name": "الإجمالي"}
    for key in ["count", "concrete", "plain", "steel"]:
        total[key] = sum(r[key] for r in results)
    return results, total
