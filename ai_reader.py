# المرحلة الثالثة (اختيارية): قراءة المخطط بالذكاء الاصطناعي.
# تحتاج مفتاح API مدفوع في متغير البيئة ANTHROPIC_API_KEY.
# لا تكتب المفتاح داخل الكود ولا ترفعه على GitHub.
import base64
import json

import anthropic

PROMPT = """هذه صورة من مخطط إنشائي فيها لوحة القواعد وجدولها.
لكل نموذج قاعدة استخرج المقاسات من الجدول وعد مرات ظهوره في اللوحة.
أرجع JSON فقط: قائمة عناصر بالمفاتيح
name, count, length, width, depth, plain_length, plain_width, bars_per_m, layers
المقاسات بالمتر."""


def read_drawing(image_bytes, media_type):
    client = anthropic.Anthropic()   # يقرأ المفتاح من متغير البيئة
    image = base64.standard_b64encode(image_bytes).decode()

    message = client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=4000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {
                "type": "base64", "media_type": media_type, "data": image}},
            {"type": "text", "text": PROMPT},
        ]}],
    )

    text = "".join(b.text for b in message.content if b.type == "text")
    # نأخذ الجزء اللي بين أول [ وآخر ]
    return json.loads(text[text.index("["): text.rindex("]") + 1])
