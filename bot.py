import html
import json
import random
import re
import sys
from collections import defaultdict

import requests
from bs4 import BeautifulSoup
from decouple import config
from openai import OpenAI


# ---------- API configuration ----------

DOTY_API_URL = "https://www.daysoftheyear.com/api/v2/today/"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

ai = OpenAI(
    api_key=config("GAPGPT_API_KEY"),
    base_url="https://api.gapgpt.ir/v1",
)


# ---------- Helpers ----------

# Page texts that look like events but are just site navigation
NOISE_WORDS = (
    "days of the year",
    "calendar",
    "today",
    "tomorrow",
    "yesterday",
    "holidays",
    "all days",
    "submit",
    "subscribe",
    "newsletter",
    "privacy",
    "terms",
    "contact",
    "about",
)


def clean_name(text):
    text = html.unescape(text or "")
    text = re.sub(r"\s+", " ", text).strip(" -–|•\u200b")
    return text


def looks_like_event(text):
    if not (4 <= len(text) <= 70):
        return False
    if not re.search(r"\bDay\b", text):
        return False
    lowered = text.lower()
    return not any(word in lowered for word in NOISE_WORDS)


def normalize_key(name):
    """Turns 'National Chocolate Day' and 'International Chocolate Day'
    into the same key, so the same event from different sites is grouped."""
    key = name.lower()
    key = re.sub(r"[^a-z0-9 ]", " ", key)
    stop = {"national", "international", "world", "global", "day", "of", "the", "for", "and"}
    words = [w for w in key.split() if w not in stop]
    return " ".join(words) or key.strip()


# ---------- Sources ----------
# Every source returns a plain list of event names.
# If one site fails, the others still work (see collect_events).

def source_doty():
    response = requests.get(
        DOTY_API_URL,
        headers={"X-Api-Key": config("DOTY_API_KEY")},
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()

    names = []
    for event in payload.get("data") or []:
        name = event.get("name") or event.get("title")
        if isinstance(name, str) and name.strip():
            names.append(clean_name(name))
    return names


def scrape_page(url, selectors):
    """Generic scraper: reads text from the given CSS selectors
    and keeps only the ones that look like a '... Day' event."""
    response = requests.get(url, headers=HEADERS, timeout=20)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    names = []
    for selector in selectors:
        for element in soup.select(selector):
            text = clean_name(element.get_text(" "))
            if looks_like_event(text):
                names.append(text)
    return names


def source_nationaltoday():
    return scrape_page("https://nationaltoday.com/today/", ["h2", "h3", "h4", "a"])


def source_checkiday():
    return scrape_page("https://www.checkiday.com/", ["h2", "h3", "a"])


def source_nationaldaycalendar():
    return scrape_page("https://nationaldaycalendar.com/", ["h2", "h3", "a"])


SOURCES = {
    "daysoftheyear": source_doty,
    "nationaltoday": source_nationaltoday,
    "checkiday": source_checkiday,
    "nationaldaycalendar": source_nationaldaycalendar,
}


# ---------- Collect events from all sources ----------

def collect_events():
    """Returns {source_name: [event names]}. A failing source is skipped."""
    results = {}

    for source_name, fetch in SOURCES.items():
        try:
            names = fetch()
            # remove duplicates inside one source, keep order
            names = list(dict.fromkeys(names))
            results[source_name] = names
            print(f"[{source_name}] {len(names)} events")
        except Exception as error:
            print(f"[{source_name}] skipped: {error}")

    if not any(results.values()):
        raise ValueError("No event names found from any source.")

    return results


# ---------- Break ties by "fun factor" ----------

def pick_most_fun(candidates):
    """From events with equal score, choose the most playful one that
    people love to celebrate (like Blue Day or Mountain Day)."""
    if len(candidates) == 1:
        return candidates[0]

    candidates = candidates[:15]  # keep the prompt small
    options = "\n".join(f"- {name}" for name in candidates)

    prompt = f"""
Here are special days that fall on the same date:

{options}

Choose the ONE that is the most playful, charming, and widely loved,
the kind of day people actually enjoy celebrating (for example
Blue Day or Mountain Day). Avoid serious, political, medical,
or sad awareness days.

Return ONLY the exact name from the list, nothing else.
"""

    try:
        response = ai.responses.create(
            model="gapgpt-deepseek-v4.1-flash",
            input=prompt,
            reasoning={"effort": "none"},
        )
        answer = response.output_text.strip().lstrip("- ").strip()

        for name in candidates:
            if name.lower() == answer.lower():
                return name
    except Exception as error:
        print(f"Fun-pick failed, choosing randomly: {error}")

    # Fallback: random choice if the AI fails or answers something unexpected
    return random.choice(candidates)


# ---------- Pick the best event ----------

def pick_event(results, show_scores=False):
    groups = defaultdict(lambda: {"names": [], "sources": set()})

    for source_name, names in results.items():
        for name in names:
            group = groups[normalize_key(name)]
            group["names"].append(name)
            group["sources"].add(source_name)

    scored = []
    for group in groups.values():
        # Prefer the most "global-sounding" name inside the group
        best_name = sorted(
            group["names"],
            key=lambda n: (not n.startswith(("International", "World")), len(n)),
        )[0]

        score = len(group["sources"]) * 10  # more sites agree = more reliable
        if best_name.startswith(("International", "World")):
            score += 5

        scored.append((score, best_name, sorted(group["sources"])))

    scored.sort(key=lambda item: item[0], reverse=True)

    if show_scores:
        for score, name, sources in scored[:10]:
            print(f"{score:>3}  {name}  {sources}")

    # Among events with the same top score, let the AI pick the most fun one
    top_score = scored[0][0]
    top = [item[1] for item in scored if item[0] == top_score]
    return pick_most_fun(top)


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
    results = collect_events()

    if "--show" in sys.argv:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return

    holiday = pick_event(results, show_scores="--scores" in sys.argv)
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
