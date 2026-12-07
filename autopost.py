"""
ระบบโพสต์ข่าวลงเพจ Facebook อัตโนมัติ
ดึงข่าวจาก RSS -> ให้ AI เรียบเรียงใหม่ -> (ทำการ์ดภาพ) -> โพสต์ผ่าน Facebook Graph API

ตัวแปรแวดล้อม (ใส่ใน GitHub Secrets):
  FB_PAGE_ID         ไอดีเพจ
  FB_PAGE_TOKEN      Page Access Token (แบบไม่หมดอายุ)
  FB_PAGE_ID_2 / FB_PAGE_TOKEN_2   เพจที่ 2 (ไม่ใส่ก็ได้)
  GEMINI_API_KEY     ถ้าใช้ ai_provider: gemini
  ANTHROPIC_API_KEY  ถ้าใช้ ai_provider: anthropic
  DRY_RUN=1          ทดสอบ ไม่โพสต์จริง (บันทึกผลไว้ในโฟลเดอร์ output/)
"""

import calendar
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import feedparser
import requests
import yaml
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, "posted.json")
OUTPUT_DIR = os.path.join(BASE, "output")
GRAPH = "https://graph.facebook.com/v27.0"
UA = {"User-Agent": "Mozilla/5.0 (compatible; NewsAutoPost/1.0)"}


# ---------------- ตั้งค่า / สถานะ ----------------

def load_config():
    with open(os.path.join(BASE, "config.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"posted": []}


def save_state(state):
    state["posted"] = state["posted"][-3000:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=0)


# ---------------- ดึงข่าว ----------------

def clean_text(s):
    s = BeautifulSoup(s or "", "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", s).strip()


def fetch_items(cfg):
    items = []
    now = time.time()
    max_age = cfg.get("max_age_hours", 6) * 3600
    for feed in cfg["feeds"]:
        try:
            r = requests.get(feed["url"], headers=UA, timeout=20)
            r.raise_for_status()
            parsed = feedparser.parse(r.content)
        except Exception as e:
            print(f"[!] ดึง RSS ไม่ได้: {feed['name']} ({e})")
            continue
        for e in parsed.entries:
            ts = e.get("published_parsed") or e.get("updated_parsed")
            ts = calendar.timegm(ts) if ts else now
            if now - ts > max_age:
                continue
            items.append({
                "id": e.get("id") or e.get("link"),
                "title": clean_text(e.get("title")),
                "link": e.get("link"),
                "summary": clean_text(e.get("summary"))[:1500],
                "source": feed["name"],
                "ts": ts,
            })
    items.sort(key=lambda x: x["ts"], reverse=True)
    return items


def keep(item, cfg):
    title = item["title"]
    inc = cfg.get("include_keywords") or []
    exc = cfg.get("exclude_keywords") or []
    if inc and not any(k in title for k in inc):
        return False
    if any(k in title for k in exc):
        return False
    return bool(title and item["link"])


def fetch_article_text(url):
    """ดึงเนื้อหาข่าวไว้ให้ AI อ่านเพื่อสรุป (ไม่ได้นำไปโพสต์ตรงๆ)"""
    try:
        r = requests.get(url, headers=UA, timeout=20)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        for t in soup(["script", "style", "nav", "header", "footer", "aside"]):
            t.decompose()
        root = soup.find("article") or soup
        paras = [p.get_text(" ", strip=True) for p in root.find_all("p")]
        text = " ".join(p for p in paras if len(p) > 40)
        return re.sub(r"\s+", " ", text)[:4000]
    except Exception as e:
        print(f"[!] อ่านเนื้อข่าวไม่ได้ ({e})")
        return ""


# ---------------- AI เรียบเรียง ----------------

def build_prompt(item, body, cfg):
    return f"""คุณคือแอดมินเพจข่าว "{cfg['page_name']}" บน Facebook
เรียบเรียงข่าวด้านล่างใหม่ด้วยภาษาของคุณเอง ห้ามคัดลอกประโยคจากต้นฉบับ
ห้ามแต่งข้อมูลเพิ่มที่ไม่มีในข่าว ถ้าข้อมูลไม่ชัดให้เขียนเท่าที่มี

สไตล์: {cfg.get('writing_style', '')}

ให้ตอบเป็น JSON เท่านั้น รูปแบบ:
{{"headline": "พาดหัวสั้น ไม่เกิน 60 ตัวอักษร สำหรับใส่บนภาพ",
  "caption": "แคปชันโพสต์ 3-5 บรรทัดสั้นๆ สรุปใจความสำคัญ (ไม่ต้องใส่แฮชแท็กและลิงก์)"}}

--- ข่าวต้นฉบับ ---
พาดหัว: {item['title']}
เกริ่น: {item['summary']}
เนื้อหา: {body}
"""


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0) if m else text)
    return {"headline": data["headline"].strip(), "caption": data["caption"].strip()}


def ai_gemini(prompt, cfg):
    key = os.environ["GEMINI_API_KEY"]
    model = cfg.get("gemini_model", "gemini-2.5-flash")
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
        },
        timeout=60,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:300]}")
    return parse_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])


def ai_anthropic(prompt, cfg):
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": cfg.get("anthropic_model", "claude-haiku-5-5"),
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Anthropic {r.status_code}: {r.text[:300]}")
    return parse_json(r.json()["content"][0]["text"])


def write_post(item, cfg):
    provider = (cfg.get("ai_provider") or "none").lower()
    summary = re.sub(r"\s*\[(…|\.\.\.)\]\s*$", "", item["summary"])[:280]
    fallback = {"headline": item["title"], "caption": summary or item["title"]}
    if provider == "none":
        return fallback
    if provider == "gemini" and not os.environ.get("GEMINI_API_KEY"):
        print("[!] ไม่มี GEMINI_API_KEY — ใช้พาดหัวเดิมแทน")
        return fallback
    if provider == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
        print("[!] ไม่มี ANTHROPIC_API_KEY — ใช้พาดหัวเดิมแทน")
        return fallback
    prompt = build_prompt(item, fetch_article_text(item["link"]), cfg)
    try:
        return ai_gemini(prompt, cfg) if provider == "gemini" else ai_anthropic(prompt, cfg)
    except Exception as e:
        print(f"[!] AI ผิดพลาด ({e}) — ใช้พาดหัวเดิมแทน")
        return fallback


# ---------------- การ์ดภาพ ----------------

def tokenize(text):
    """ตัดคำภาษาไทยเพื่อขึ้นบรรทัดใหม่ได้สวย"""
    try:
        from pythainlp.tokenize import word_tokenize
        return word_tokenize(text, engine="newmm", keep_whitespace=True)
    except Exception:
        # สำรอง: ตัดเป็นกลุ่มตัวอักษร ไม่แยกสระ/วรรณยุกต์ออกจากพยัญชนะ
        no_start = set("ะัาำิีึืฺุู็่้๊๋์ํ๎ๅ")
        no_end = set("เแโใไ")
        toks = []
        for ch in text:
            if toks and (ch in no_start or toks[-1][-1] in no_end
                         or (ch.isascii() and ch.isalnum() and toks[-1][-1].isascii() and toks[-1][-1].isalnum())):
                toks[-1] += ch
            else:
                toks.append(ch)
        return toks


def wrap(text, font, max_w):
    lines, cur = [], ""
    for tok in tokenize(text):
        trial = cur + tok
        if cur and font.getlength(trial) > max_w:
            lines.append(cur.strip())
            cur = tok.lstrip()
        else:
            cur = trial
    if cur.strip():
        lines.append(cur.strip())
    return lines


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def make_card(headline, source, cfg, page_name=None):
    c = cfg.get("card", {})
    W = H = 1080
    top, bot = hex_rgb(c.get("bg_top", "#0F172A")), hex_rgb(c.get("bg_bottom", "#1E3A8A"))
    accent, fg = hex_rgb(c.get("accent", "#FACC15")), hex_rgb(c.get("text", "#FFFFFF"))

    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))

    bold = os.path.join(BASE, "fonts", "Kanit-Bold.ttf")
    reg = os.path.join(BASE, "fonts", "Kanit-Regular.ttf")
    pad = 90

    # หัวการ์ด: ชื่อเพจ
    f_brand = ImageFont.truetype(bold, 44)
    d.rectangle([pad, pad, pad + 14, pad + 60], fill=accent)
    d.text((pad + 34, pad - 2), page_name or cfg.get("page_name", ""), font=f_brand, fill=accent)

    # พาดหัว: ลดขนาดฟอนต์จนพอดี
    max_w = W - pad * 2
    for size in range(96, 40, -4):
        f = ImageFont.truetype(bold, size)
        lines = wrap(headline, f, max_w)
        line_h = int(size * 1.45)
        if len(lines) <= 6 and len(lines) * line_h < H - 420:
            break
    y = (H - len(lines) * line_h) // 2 + 20
    for ln in lines:
        d.text((pad, y), ln, font=f, fill=fg)
        y += line_h

    # ท้ายการ์ด: ที่มา + วันที่
    f_foot = ImageFont.truetype(reg, 34)
    d.line([(pad, H - pad - 70), (W - pad, H - pad - 70)], fill=accent, width=3)
    date = datetime.now(timezone.utc).astimezone().strftime("%d/%m/%Y")
    d.text((pad, H - pad - 48), f"ที่มา: {source}", font=f_foot, fill=fg)
    d.text((W - pad, H - pad - 48), date, font=f_foot, fill=fg, anchor="ra")

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ---------------- โพสต์ Facebook ----------------

def fb_check(r):
    data = r.json()
    if r.status_code != 200 or "error" in data:
        raise RuntimeError(f"Facebook: {data.get('error', {}).get('message', r.text[:300])}")
    return data


def post_link(page_id, token, message, link):
    r = requests.post(f"{GRAPH}/{page_id}/feed",
                      data={"message": message, "link": link, "access_token": token}, timeout=60)
    return fb_check(r)


def post_photo(page_id, token, message, png):
    r = requests.post(f"{GRAPH}/{page_id}/photos",
                      data={"caption": message, "published": "true", "access_token": token},
                      files={"source": ("card.png", png, "image/png")}, timeout=120)
    return fb_check(r)


# ---------------- main ----------------

def get_pages(cfg):
    """อ่านเพจจาก FB_PAGE_ID/FB_PAGE_TOKEN และ FB_PAGE_ID_2/FB_PAGE_TOKEN_2 ..."""
    names = {str(k): v for k, v in (cfg.get("pages") or {}).items()}
    pages = []
    for suffix in ["", "_2", "_3", "_4", "_5"]:
        pid = (os.environ.get("FB_PAGE_ID" + suffix) or "").strip()
        tok = (os.environ.get("FB_PAGE_TOKEN" + suffix) or "").strip()
        if pid and tok:
            pages.append({"id": pid, "token": tok, "name": names.get(pid, cfg.get("page_name", ""))})
    return pages


def main():
    cfg = load_config()
    state = load_state()
    posted = set(state["posted"])
    pages = get_pages(cfg)
    dry = os.environ.get("DRY_RUN") == "1" or not pages
    if dry:
        print("== โหมดทดสอบ (DRY RUN): ไม่โพสต์จริง ==")
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        if not pages:
            pages = [{"id": str(k), "token": "", "name": v} for k, v in (cfg.get("pages") or {}).items()] \
                    or [{"id": "test", "token": "", "name": cfg.get("page_name", "")}]
    print("เพจ: " + ", ".join(p["name"] for p in pages))

    def done(page, item):
        return f"{page['id']}|{item['id']}" in posted

    items = [i for i in fetch_items(cfg)
             if keep(i, cfg) and not all(done(p, i) for p in pages)]
    # กันข่าวพาดหัวซ้ำจากหลายสำนัก
    seen_titles, unique = set(), []
    for i in items:
        key = re.sub(r"\W", "", i["title"])[:40]
        if key not in seen_titles:
            seen_titles.add(key)
            unique.append(i)
    todo = unique[: cfg.get("max_posts_per_run", 2)]
    print(f"พบข่าวใหม่ {len(unique)} ข่าว จะโพสต์ {len(todo)} ข่าว")

    mode = cfg.get("post_mode", "link")
    tags = " ".join(cfg.get("hashtags") or [])
    attempts = failures = 0
    for n, item in enumerate(todo, 1):
        print(f"\n[{n}] {item['source']}: {item['title']}")
        post = write_post(item, cfg)
        if mode == "card":
            message = f"{post['caption']}\n\n{tags}\n\nที่มา: {item['source']}\n{item['link']}"
        else:
            message = f"{post['caption']}\n\n{tags}\n\nที่มา: {item['source']}"

        for pi, page in enumerate(pages, 1):
            if done(page, item):
                continue
            if dry:
                base = os.path.join(OUTPUT_DIR, f"post{n}_page{pi}")
                with open(base + ".txt", "w", encoding="utf-8") as f:
                    f.write(f"PAGE: {page['name']}\nHEADLINE: {post['headline']}\nLINK: {item['link']}\n\n{message}\n")
                if mode == "card":
                    with open(base + ".png", "wb") as f:
                        f.write(make_card(post["headline"], item["source"], cfg, page["name"]))
                print(f"  [{page['name']}]\n{message}")
                continue

            attempts += 1
            try:
                if mode == "card":
                    png = make_card(post["headline"], item["source"], cfg, page["name"])
                    res = post_photo(page["id"], page["token"], message, png)
                else:
                    res = post_link(page["id"], page["token"], message, item["link"])
                print(f"  ✓ [{page['name']}] โพสต์แล้ว id={res.get('post_id') or res.get('id')}")
                key = f"{page['id']}|{item['id']}"
                posted.add(key)
                state["posted"].append(key)
                save_state(state)
            except Exception as e:
                failures += 1
                print(f"  ✗ [{page['name']}] โพสต์ไม่สำเร็จ: {e}")
        if not dry and n < len(todo):
            time.sleep(20)

    if attempts and failures == attempts:
        sys.exit(1)


if __name__ == "__main__":
    main()
