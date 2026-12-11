
import html
import json
import sys

import requests
from decouple import config
from openai import OpenAI


# ---------- APIs ----------

DOTY_API_URL = "https://www.daysoftheyear.com/api/v2/today/"

ai = OpenAI(
    api_key=config("GAPGPT_API_KEY"),
    base_url="https://api.gapgpt.ir/v1",
)


# ---------- Get today's events ----------

def fetch_today():
    response = requests.get(
        DOTY_API_URL,
        headers={"X-Api-Key": config("DOTY_API_KEY")},
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


def pick_event(payload):
    names = []

    for event in payload.get("data") or []:
        name = event.get("name") or event.get("title")

        if isinstance(name, str) and name.strip():
            names.append(html.unescape(name).strip())

    if not names:
        raise ValueError("No event names found.")

    for name in names:
        if name.startswith(("International", "World")) and "Day" in name:
            return name

    for name in names:
        if "Day" in name:
            return name

    return names[0]


# ---------- Generate bilingual content ----------

def generate_content(holiday_name):
    prompt = f"""
Create a very short and friendly bilingual message for this special day:

{holiday_name}

Return ONLY valid JSON with these exact keys:

{{
    "emoji": "one relevant emoji",
    "name_en": "English name",
    "name_fa": "Persian name",
    "description_en": "One short, simple activity suggestion in English.",
    "description_fa": "The same suggestion in natural Persian."
}}

Rules:
- Use exactly ONE emoji.
- Keep the activity simple, cozy, and easy to do.
- Keep each description to one short sentence.
- Make the Persian natural and conversational, not a literal translation.
- Do not include introductions, facts, explanations, or Markdown.
- Do not invent historical information.
"""

    response = ai.responses.create(
        model="gapgpt-deepseek-v4.1-flash",
        input=prompt,
        reasoning={"effort": "none"},
    )

    data = json.loads(response.output_text)

    required_keys = [
        "emoji",
        "name_en",
        "name_fa",
        "description_en",
        "description_fa",
    ]

    if not all(isinstance(data.get(key), str) and data[key].strip()
               for key in required_keys):
        raise ValueError("Invalid AI response.")

    return data


# ---------- Build Telegram message ----------

def build_message(data):
    emoji = html.escape(data["emoji"])
    name_en = html.escape(data["name_en"])
    name_fa = html.escape(data["name_fa"])
    description_en = html.escape(data["description_en"])
    description_fa = html.escape(data["description_fa"])

    return (
        f"{emoji} <b>{name_en} | {name_fa}</b>\n\n"
        f"{description_en}\n"
        f"{description_fa}\n\n"
        '<a href="https://www.daysoftheyear.com">Days Of The Year</a>'
    )


# ---------- Send to Telegram ----------

def send(message):
    token = config("TELEGRAM_TOKEN")

    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": config("CHAT_ID"),
            "text": message,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        },
        timeout=20,
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result}")


# ---------- Main ----------

def main():
    payload = fetch_today()

    if "--show" in sys.argv:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    holiday = pick_event(payload)
    content = generate_content(holiday)
    message = build_message(content)

    if "--preview" in sys.argv:
        print(message)
        return

    send(message)
    print("Message sent successfully!")


if __name__ == "__main__":
    main()
