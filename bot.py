
import html
import json
import sys

import requests
from decouple import config
from openai import OpenAI


# ---------- API configuration ----------

DOTY_API_URL = "https://www.daysoftheyear.com/api/v2/today/"

ai = OpenAI(
    api_key=config("GAPGPT_API_KEY"),
    base_url="https://api.gapgpt.ir/v1",
)


# ---------- Fetch today's events ----------

def fetch_today():
    response = requests.get(
        DOTY_API_URL,
        headers={"X-Api-Key": config("DOTY_API_KEY")},
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


# ---------- Pick the best event ----------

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
Create a short, warm, cozy, and memorable bilingual message
about this special day:

{holiday_name}

Return ONLY valid JSON with these exact keys:

{{
    "emoji": "one relevant emoji",
    "name_en": "English holiday name",
    "name_fa": "Persian holiday name",
    "description_en": "A short beautiful sentence.",
    "description_fa": "The same sentence in natural Persian."
}}

Choose the most suitable style:
- A cozy, thoughtful sentence.
- A charming, surprising, verified little fact.
- An original poetic sentence that feels like a memorable quote.
- A small, delightful everyday observation.

Rules:
- The sentence must be directly connected to the special day.
- Make it feel like a warm thought shared between friends.
- Be charming, playful, gentle, and sometimes a little poetic.
- Avoid formal, educational, corporate, or motivational language.
- Do not sound like a textbook or an encyclopedia.
- Do not use famous quotes or attribute sentences to famous people.
- Original sentences are welcome, even if they sound like quotes.
- Facts must be accurate. Never invent facts.
- English and Persian must have the same meaning.
- Persian must sound natural and conversational.
- Use exactly ONE relevant emoji.
- Keep the description to one short sentence.
- No introductions, labels, explanations, or Markdown.
"""

    response = ai.responses.create(
        model="gapgpt-deepseek-v4.1-flash",
        input=prompt,
        reasoning={"effort": "none"},
    )

    content = response.output_text.strip()

    # Remove possible Markdown code fences
    if content.startswith("```"):
        content = content.split("\n", 1)[1]
        content = content.rsplit("```", 1)[0].strip()

    data = json.loads(content)

    required_keys = [
        "emoji",
        "name_en",
        "name_fa",
        "description_en",
        "description_fa",
    ]

    for key in required_keys:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"Invalid or missing field: {key}")

    return data


# ---------- Build separate messages ----------

def build_message(data):
    emoji = html.escape(data["emoji"])

    english = (
        f"{emoji} <b>{html.escape(data['name_en'])}</b>\n\n"
        f"{html.escape(data['description_en'])}"
    )

    persian = (
        f"{emoji} <b>{html.escape(data['name_fa'])}</b>\n\n"
        f"{html.escape(data['description_fa'])}"
    )

    return english, persian


# ---------- Send Telegram message ----------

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
    print(f"Selected holiday: {holiday}")

    content = generate_content(holiday)
    english, persian = build_message(content)

    if "--preview" in sys.argv:
        print("\n--- ENGLISH ---\n")
        print(english)

        print("\n--- PERSIAN ---\n")
        print(persian)
        return

    send(english)
    send(persian)

    print("Both messages sent successfully!")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Error: {error}")
        sys.exit(1)
