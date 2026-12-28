import os
import re
import json
import base64
import urllib.request
import urllib.error
from datetime import datetime, timezone

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()

POSTS_FILE = "posts.js"
IMAGES_DIR = "images"


def http_json_request(url: str, payload: dict, headers: dict, timeout: int = 60) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from e


def generate_post_with_gemini(topic: str) -> dict:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY missing in environment/secrets.")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
    )
    prompt = (
        f"Write a short, helpful tech blog post about: {topic}. "
        "Return STRICT JSON only (no markdown fences) with keys: "
        'title, slug, excerpt, content, image_prompt.'
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    res = http_json_request(
        url,
        payload,
        headers={"Content-Type": "application/json"},
        timeout=60,
    )
    text = (
        res.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    post = json.loads(cleaned)

    slug = re.sub(r"[^a-z0-9-]+", "-", post.get("slug", topic).lower()).strip("-")
    if not slug:
        slug = f"post-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    return {
        "slug": slug,
        "title": post.get("title", topic),
        "excerpt": post.get("excerpt", ""),
        "content": post.get("content", ""),
        "image_prompt": post.get(
            "image_prompt",
            f"Clean photorealistic editorial tech banner for {topic}, no text, dark charcoal and gold accents",
        ),
    }


def generate_image_with_openai(prompt: str, slug: str) -> str:
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY missing in environment/secrets.")

    os.makedirs(IMAGES_DIR, exist_ok=True)
    out_path = os.path.join(IMAGES_DIR, f"{slug}.png")

    url = "https://api.openai.com/v1/images/generations"
    payload = {
        "model": "gpt-image-1",
        "prompt": prompt,
        "size": "1536x1024",
    }
    res = http_json_request(
        url,
        payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENAI_API_KEY}",
        },
        timeout=120,
    )

    b64_data = res.get("data", [{}])[0].get("b64_json")
    if not b64_data:
        raise RuntimeError(f"OpenAI image response did not include b64_json: {res}")

    with open(out_path, "wb") as f:
        f.write(base64.b64decode(b64_data))

    return out_path.replace("\\", "/")


def load_existing_posts(path: str) -> list:
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read().strip()

    match = re.search(r"(\[[\s\S]*\])\s*;?\s*$", raw)
    if not match:
        return []
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return []


def save_posts_js(path: str, posts: list) -> None:
    js_body = "const POSTS = " + json.dumps(posts, indent=2, ensure_ascii=False) + ";\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(js_body)


def main():
    topic = os.environ.get(
        "POST_TOPIC",
        "5 practical Android battery and performance tips for daily use",
    ).strip()

    post = generate_post_with_gemini(topic)
    image_path = generate_image_with_openai(post["image_prompt"], post["slug"])

    entry = {
        "slug": post["slug"],
        "title": post["title"],
        "excerpt": post["excerpt"],
        "content": post["content"],
        "image": image_path,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }

    posts = load_existing_posts(POSTS_FILE)
    posts = [p for p in posts if p.get("slug") != entry["slug"]]
    posts.insert(0, entry)
    save_posts_js(POSTS_FILE, posts)

    print(f"Saved post '{entry['slug']}' with image '{image_path}' to {POSTS_FILE}")


if __name__ == "__main__":
    main()
