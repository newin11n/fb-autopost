"""
แก้แคปชันโพสต์ข่าวย้อนหลัง: เขียนเนื้อข่าวเต็มแทนแคปชันสั้นเดิม (ภาพ/ไลก์/คอมเมนต์อยู่เหมือนเดิม)
แก้เฉพาะโพสต์ที่ระบบ GitHub โพสต์ (ลิงก์ข่าวอยู่ใน posted.json) ไม่แตะโพสต์บอลสดหรือการ์ดจากคอม

  python fix_captions.py --since 2026-12-08          # แก้จริง
  python fix_captions.py --since 2026-12-08 --dry    # แค่แสดงว่าจะแก้อะไร
"""
import json
import os
import re
import sys
import time
from datetime import datetime

import requests
import yaml

import autopost as a

BASE = os.path.dirname(os.path.abspath(__file__))
MIN_OK = 350          # แคปชันเดิมยาวเกินนี้ถือว่าแก้แล้ว/ดีอยู่แล้ว ข้าม


def page_posts(page_id, token, since_ts):
    url = f"{a.GRAPH}/{page_id}/published_posts"
    params = {"since": since_ts, "limit": 100, "fields": "id,message,created_time", "access_token": token}
    out = []
    for _ in range(20):
        data = requests.get(url, params=params, timeout=30).json()
        if "error" in data:
            print(f"  [!] ดึงโพสต์ไม่ได้: {data['error'].get('message')}")
            break
        out += data.get("data", [])
        nxt = (data.get("paging") or {}).get("next")
        if not nxt:
            break
        url, params = nxt, None
    return out


def host(url):
    h = re.sub(r"^https?://", "", url).split("/")[0].lower()
    if h.endswith("uecdn.es"):
        return "marca.com"
    return re.sub(r"^(www|feeds)\.", "", h)


def split_message(msg):
    """แยกแคปชันเดิม / ชื่อแหล่ง / ลิงก์ จากข้อความโพสต์ที่ระบบสร้าง"""
    m = re.search(r"\n\nที่มา: (.+?)\n(https?://\S+)", msg or "")
    if not m:
        return None
    return msg[:m.start()].strip(), m.group(1).strip(), m.group(2).strip()


def edit(post_id, message, token):
    r = requests.post(f"{a.GRAPH}/{post_id}", data={"message": message, "access_token": token}, timeout=60)
    res = r.json()
    time.sleep(3)
    if res.get("success") or res.get("id"):
        print("  ✓ แก้แล้ว")
        return 1
    print(f"  [!] แก้ไม่ได้: {(res.get('error') or {}).get('message', res)}")
    return 0


def ai_tags(text, cfg):
    """ให้ AI เลือกแฮชแท็กตามเนื้อข่าว 3-5 อัน (ไม่แตะเนื้อข่าว)"""
    prompt = (
        'อ่านข่าวด้านล่าง แล้วเลือกแฮชแท็กที่เกี่ยวข้อง 3-5 อัน เช่น ชื่อคน ทีม องค์กร สถานที่ หรือประเด็นหลัก '
        'ขึ้นต้นด้วย # เขียนติดกันไม่มีเว้นวรรค ใช้ภาษาไทยหรืออังกฤษตามที่คนไทยค้นหาจริง\n'
        'ตอบเป็น JSON เท่านั้น: {"headline": "", "caption": "", "tags": ["#...", "#..."]}\n\n' + text[:3000])
    for attempt in range(3):
        try:
            tags = []
            for t in a.ai_gemini(prompt, cfg).get("tags") or []:
                t = "#" + re.sub(r"[^\w\u0E00-\u0E7F]", "", a.fix_thai(str(t)).lstrip("#"))
                if 2 < len(t) <= 40 and t.lower() not in [x.lower() for x in tags]:
                    tags.append(t)
            return tags[:5]
        except Exception as e:
            print(f"  [!] AI ผิดพลาด ({str(e)[:120]})")
            time.sleep(10 * (attempt + 1))
    return []


def main():
    args = sys.argv[1:]
    dry = "--dry" in args or os.environ.get("DRY_RUN") == "1"
    tags_only = "--tags" in args or os.environ.get("MODE") == "tags"
    links_only = "--links" in args or os.environ.get("MODE") == "links"
    since = args[args.index("--since") + 1] if "--since" in args else datetime.now(a.BKK).strftime("%Y-%m-%d")
    since_ts = int(datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=a.BKK).timestamp())
    with open(os.path.join(BASE, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    tokens = a.load_tokens()
    print(f"== แก้แคปชันย้อนหลังตั้งแต่ {since} {'(ทดสอบ ไม่แก้จริง)' if dry else ''} ==")
    total = fixed = 0
    for page_id, page_cfg in cfg["pages"].items():
        page_id = str(page_id)
        page = dict(page_cfg, id=page_id)
        token = tokens.get(page_id)
        print(f"\n========== {page['name']} ==========")
        if not token:
            print("  ไม่มี token — ข้าม")
            continue
        tags = " ".join(page.get("hashtags") or [])
        hosts = {host(f["url"]) for f in page.get("feeds", []) if f.get("url")}
        shown = 0
        for p in page_posts(page_id, token, since_ts):
            parts = split_message(p.get("message"))
            if not parts:
                continue                       # ไม่ใช่โพสต์ข่าวจากระบบนี้ (บอลสด/การ์ดจากคอม)
            old, source, link = parts
            if host(link) not in hosts:
                continue                       # ลิงก์ไม่ได้มาจากแหล่งข่าว RSS ของระบบนี้ (เช่นการ์ดจาก X)
            total += 1
            if links_only:   # เอาลิงก์ต้นทางออก เหลือแค่ "ที่มา: <สำนักข่าว>" (ไม่แตะเนื้อข่าว/แฮชแท็ก)
                msg = p["message"]
                message = msg.replace(f"ที่มา: {source}\n{link}", f"ที่มา: {source}", 1)
                print(f"[{p['id']}] {old.split(chr(10))[0][:60]}")
                if dry:
                    shown += 1
                    if shown >= 5:
                        break
                    continue
                fixed += edit(p["id"], message, token)
                continue
            if tags_only:
                page_tags = [t.lower() for t in page.get("hashtags") or []]
                cur = re.findall(r"#\S+", p["message"][p["message"].index(link) + len(link):])
                if any(t.lower() not in page_tags for t in cur):
                    print(f"- ข้าม (มีแฮชแท็กข่าวแล้ว) {p['id']}")
                    continue
                new_tags = ai_tags(old, cfg)
                if not new_tags:
                    print(f"- ข้าม (AI เลือกแฮชแท็กไม่ได้) {p['id']}")
                    continue
                message = f"{old}\n\nที่มา: {source}\n{link}\n\n{a.hashtags(page, {'tags': new_tags})}"
                print(f"[{p['id']}] {old.split(chr(10))[0][:60]}\n  + {' '.join(new_tags)}")
                if dry:
                    shown += 1
                    if shown >= 5:
                        break
                    continue
                fixed += edit(p["id"], message, token)
                continue
            if len(old) >= MIN_OK:
                print(f"- ข้าม (ยาวพออยู่แล้ว) {p['id']}")
                continue
            item = {"link": link, "source": source, "google": False, "summary": "", "title": ""}
            a.fetch_article(item)
            item["title"] = item.get("_title") or old.split("\n")[0]
            item["summary"] = old
            post, ok = a.write_post(item, cfg, page)
            new = (post.get("caption") or "").strip()
            if not ok or len(new) <= len(old):
                print(f"- ข้าม (เขียนใหม่ไม่ได้ดีกว่าเดิม) {p['id']} {item['title'][:50]}")
                continue
            message = f"{new}\n\nที่มา: {source}\n{link}\n\n{a.hashtags(page, post)}"
            print(f"\n[{p['id']}] {item['title'][:70]}\n  เดิม {len(old)} ตัวอักษร -> ใหม่ {len(new)} ตัวอักษร")
            print("  " + (new if dry else new[:300]).replace("\n", "\n  "))
            if dry:
                shown += 1
                if shown >= 3:   # ทดสอบ: ดูตัวอย่างเพจละ 3 โพสต์พอ ไม่เปลืองโควตา AI
                    break
                continue
            fixed += edit(p["id"], message, token)
    print(f"\nสรุป: โพสต์ข่าวที่เข้าข่าย {total} | แก้แล้ว {fixed}")


if __name__ == "__main__":
    main()
