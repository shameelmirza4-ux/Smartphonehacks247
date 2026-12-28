import base64
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()

GEMINI_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GEMINI_MODELS",
        "gemini-2.5-flash-lite,gemini-2.5-flash,gemini-3.5-flash-lite",
    ).split(",")
    if m.strip()
]

POSTS_FILE = os.environ.get("POSTS_FILE", "posts.js")
IMAGES_DIR = os.environ.get("IMAGES_DIR", "images")
OPENAI_IMAGE_MODEL = os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-1").strip()


def http_json_request(url: str, payload: dict, headers: dict, timeout: int = 60) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from e


def extract_json_object(raw_text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if not match:
            raise RuntimeError(f"Gemini did not return valid JSON: {raw_text[:400]}")
        parsed = json.loads(match.group(0))

    if not isinstance(parsed, dict):
        raise RuntimeError("Gemini JSON root must be an object.")
    return parsed


def generate_post_with_gemini(topic: str) -> dict:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY missing in environment/secrets.")

    prompt = (
        f"Write a short, helpful tech blog post about: {topic}. "
        "Return STRICT JSON only (no markdown fences) with keys: "
        "title, slug, excerpt, content, image_prompt."
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }

    errors = []
    res = None
    for model in GEMINI_MODELS:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={GEMINI_API_KEY}"
        )
        try:
            res = http_json_request(
                url,
                payload,
                headers={"Content-Type": "application/json"},
                timeout=60,
            )
            print(f"Generated post using Gemini model: {model}")
            break
        except RuntimeError as err:
            errors.append(f"{model}: {err}")

    if res is None:
        raise RuntimeError("All Gemini models failed -> " + " | ".join(errors))

    candidates = res.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise RuntimeError(f"Empty Gemini response: {res}")

    post = extract_json_object(text)

    raw_slug = str(post.get("slug") or post.get("title") or topic).lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", raw_slug).strip("-")
    if not slug:
        slug = f"post-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    title = str(post.get("title") or topic).strip()
    excerpt = str(post.get("excerpt") or "").strip()
    content = str(post.get("content") or "").strip()
    image_prompt = str(
        post.get("image_prompt")
        or f"Clean photorealistic editorial tech banner for {topic}, no text, dark charcoal and gold accents"
    ).strip()

    return {
        "slug": slug,
        "title": title,
        "excerpt": excerpt,
        "content": content,
        "image_prompt": image_prompt,
    }


def generate_image_with_openai(prompt: str, slug: str):
    if not OPENAI_API_KEY:
        print("OPENAI_API_KEY missing; skipping image generation.")
        return None

    os.makedirs(IMAGES_DIR, exist_ok=True)
    out_path = os.path.join(IMAGES_DIR, f"{slug}.png")

    url = "https://api.openai.com/v1/images/generations"
    payload = {
        "model": OPENAI_IMAGE_MODEL,
        "prompt": prompt,
        "size": "1536x1024",
    }

    try:
        res = http_json_request(
            url,
            payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {OPENAI_API_KEY}",
            },
            timeout=120,
        )
    except RuntimeError as err:
        print(f"OpenAI image failed, continuing without image: {err}")
        return None

    data = res.get("data") or []
    b64_data = data[0].get("b64_json") if data and isinstance(data[0], dict) else None
    if not b64_data:
        print(f"OpenAI image response missing b64_json: {res}")
        return None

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
        data = json.loads(match.group(1))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def unique_slug(base_slug: str, existing_posts: list) -> str:
    existing = {p.get("slug") for p in existing_posts if isinstance(p, dict)}
    if base_slug not in existing:
        return base_slug
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{base_slug}-{stamp}"


def save_posts_js(path: str, posts: list) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    js_body = "const POSTS = " + json.dumps(posts, indent=2, ensure_ascii=False) + ";\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(js_body)


def main():
    topic = os.environ.get(
        "POST_TOPIC",
        "5 practical Android battery and performance tips for daily use",
    ).strip()

    posts = load_existing_posts(POSTS_FILE)
    post = generate_post_with_gemini(topic)
    slug = unique_slug(post["slug"], posts)
    image_path = generate_image_with_openai(post["image_prompt"], slug)

    entry = {
        "slug": slug,
        "title": post["title"],
        "excerpt": post["excerpt"],
        "content": post["content"],
        "image": image_path,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }

    posts.insert(0, entry)
    save_posts_js(POSTS_FILE, posts)

    print(f"Saved post '{entry['slug']}' with image '{image_path or 'none'}' to {POSTS_FILE}")


if __name__ == "__main__":
    main()
