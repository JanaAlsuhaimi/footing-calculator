#  جميع الحسابات الخاصة بالقواعد.
# هذا الملف يحافظ على معادلات الحساب الأساسية.

import csv
import math

COVER = 0.075
PLAIN_DEPTH = 0.10
BAR_DIAMETER = 14

REQUIRED = [
    "count", "length", "width", "depth",
    "plain_length", "plain_width", "bars_per_m"
]


def read_footings(path):
    footings = []
    with open(path, encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            for key in row:
                if key != "name" and row[key] not in (None, ""):
                    row[key] = float(row[key])
            footings.append(row)
    return footings


def missing_fields(footing):
    bad = []
    for key in REQUIRED:
        value = footing.get(key)
        if value is None or (
            isinstance(value, float) and math.isnan(value)
        ):
            bad.append(key)
    return bad


def bars_count(distance, bars_per_m, cover=COVER):
    spaces = (distance - 2 * cover) * bars_per_m
    return math.ceil(round(spaces, 4)) + 1


def steel_weight(footing, cover=COVER):
    diameter = footing.get("diameter") or BAR_DIAMETER
    layers = footing.get("layers") or 1

    leg = footing["depth"] - 2 * cover
    long_bar = footing["length"] - 2 * cover + 2 * leg
    short_bar = footing["width"] - 2 * cover + 2 * leg

    total_meters = (
        bars_count(footing["width"], footing["bars_per_m"], cover) * long_bar
        + bars_count(footing["length"], footing["bars_per_m"], cover) * short_bar
    )

    kg_per_meter = diameter ** 2 / 162
    return total_meters * kg_per_meter * layers


def calculate(footings, waste=0.0, cover=COVER):
    results = []
    for footing in footings:
        count = footing["count"]
        plain_depth = footing.get("plain_depth") or PLAIN_DEPTH

        results.append({
            "name": footing["name"],
            "count": int(count),
            "concrete": (
                footing["length"] * footing["width"]
                * footing["depth"] * count
            ),
            "plain": (
                footing["plain_length"] * footing["plain_width"]
                * plain_depth * count
            ),
            "steel": steel_weight(footing, cover) * count * (1 + waste),
        })

    total = {"name": "الإجمالي"}
    for key in ["count", "concrete", "plain", "steel"]:
        total[key] = sum(row[key] for row in results)

    return results, total

