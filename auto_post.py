import json
import os
import re
from datetime import datetime, timedelta, timezone
import urllib.request

CATEGORIES = ["Reviews", "Android", "Hacks", "Battery", "Camera", "News", "Storage", "Privacy"]
POSTS_FILE = "posts.js"


def get_pkt_date():
    pkt = timezone(timedelta(hours=5))
    return datetime.now(pkt).strftime("%Y-%m-%d")


def read_posts_file():
    with open(POSTS_FILE, "r", encoding="utf-8") as f:
        return f.read()


def get_next_category(content):
    match = re.search(r'"category"\s*:\s*"([^"]+)"', content)
    if match and match.group(1) in CATEGORIES:
        last_idx = CATEGORIES.index(match.group(1))
        return CATEGORIES[(last_idx + 1) % len(CATEGORIES)]
    return CATEGORIES[0]


def generate_post(category, date_str):
    api_key = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"

    prompt = f"""
Create ONE original, practical, SEO-optimized blog post for SmartphoneHacks247 in strict JSON format.
Category: {category}
Date: {date_str}
If Category is "Reviews", pick a real popular smartphone (like Samsung Galaxy S25 Ultra, iPhone 16 Pro, Pixel 9 Pro, OnePlus 13, etc.).

Return ONLY a valid JSON object (no markdown fences, no extra text) with these exact keys:
- "slug": lowercase hyphenated URL slug
- "title": catchy SEO title
- "category": "{category}"
- "author": "Editorial Team"
- "date": "{date_str}"
- "readTime": "4 min read"
- "views": "1,250"
- "excerpt": 1 concise engaging sentence
- "image": "default-{category.lower()}.png"
- "featured": true
- "pick": false
- "takeaways": array of 3 short bullet strings
- "content": full structured article text with newline characters (\\n\\n), numbered practical tips, and a short Verdict ending with "Follow SmartphoneHacks247"
"""

    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7},
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    raw_text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text, flags=re.MULTILINE).strip()
    return json.loads(raw_text)


def insert_post(file_content, new_post):
    post_json = json.dumps(new_post, indent=2, ensure_ascii=False)
    indented = "\n".join("  " + line for line in post_json.splitlines())
    idx = file_content.find("[")
    if idx == -1:
        raise ValueError("Could not find array '[' in posts.js")
    return file_content[: idx + 1] + "\n" + indented + ",\n" + file_content[idx + 1 :]


if __name__ == "__main__":
    date_str = get_pkt_date()
    content = read_posts_file()
    if f'"{date_str}"' in content:
        print(f"Post for {date_str} already exists. Skipping.")
        raise SystemExit(0)
    category = get_next_category(content)
    print(f"Generating {category} post for {date_str}...")
    new_post = generate_post(category, date_str)
    updated = insert_post(content, new_post)
    with open(POSTS_FILE, "w", encoding="utf-8") as f:
        f.write(updated)
    print("Successfully added new post to posts.js!")
