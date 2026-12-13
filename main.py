# النسخة الأولى: تشتغل في الطرفية. شغلها بـ:  python main.py
from footings import read_footings, calculate

footings = read_footings("footings.csv")
results, total = calculate(footings)

for r in results + [total]:
    print(f"{r['name']}: العدد {r['count']:.0f} | مسلحة {r['concrete']:.2f} م3 "
          f"| عادية {r['plain']:.2f} م3 | حديد {r['steel']:.0f} كجم")
