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


def main():
    args = sys.argv[1:]
    dry = "--dry" in args or os.environ.get("DRY_RUN") == "1"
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
            r = requests.post(f"{a.GRAPH}/{p['id']}", data={"message": message, "access_token": token}, timeout=60)
            res = r.json()
            if res.get("success") or res.get("id"):
                fixed += 1
                print("  ✓ แก้แล้ว")
            else:
                print(f"  [!] แก้ไม่ได้: {(res.get('error') or {}).get('message', res)}")
            time.sleep(3)
    print(f"\nสรุป: โพสต์ข่าวที่เข้าข่าย {total} | แก้แล้ว {fixed}")


if __name__ == "__main__":
    main()
