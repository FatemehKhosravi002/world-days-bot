import html
import json
import sys

import requests
from decouple import config

API_URL = "https://www.daysoftheyear.com/api/v2/today/"


def fetch_today():
    response = requests.get(
        API_URL,
        headers={"X-Api-Key": config("DOTY_API_KEY")},
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


def pick_event(payload):
    # فرض: رویدادها تو data هستن و هر کدوم name یا title دارن
    names = []
    for event in payload.get("data") or []:
        name = event.get("name") or event.get("title")
        if isinstance(name, str):
            names.append(html.unescape(name))

    if not names:
        raise SystemExit("No event names found. Run: python bot.py --show")

    # پلن رایگان فیلتر نداره، پس خودمون انتخاب می‌کنیم:
    # اول International/World Day، بعد هر Day، وگرنه اولین مورد
    for name in names:
        if name.startswith(("International", "World")) and "Day" in name:
            return name
    for name in names:
        if "Day" in name:
            return name
    return names[0]


def build_message(name):
    # لینک آخر، شرط استفاده از پلن رایگانه
    return (
        f"Today is {html.escape(name)}\n\n"
        'Powered by <a href="https://www.daysoftheyear.com">Days Of The Year</a>'
    )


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
    if not response.ok:
        raise SystemExit(f"Telegram error: {response.text}")


def main():
    payload = fetch_today()
    if "--show" in sys.argv:  # فقط جواب خام API رو ببین، چیزی نفرست
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    send(build_message(pick_event(payload)))


if __name__ == "__main__":
    main()

