# النسخة الأولى: تشتغل في الطرفية. شغلها بـ:  python main.py
from pathlib import Path

from footings import read_footings, calculate

CSV_PATH = Path(__file__).resolve().parent / "footings.csv"

footings = read_footings(CSV_PATH)
results, total = calculate(footings)

for r in results + [total]:
    print(f"{r['name']}: العدد {r['count']:.0f} | مسلحة {r['concrete']:.2f} م3 "
          f"| عادية {r['plain']:.2f} م3 | حديد {r['steel']:.0f} كجم")
