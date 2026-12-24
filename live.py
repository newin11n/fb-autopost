"""
อัปเดตสดตอนเรอัล มาดริดลงแข่ง -> โพสต์ลงเพจวินดิสต้า
ข้อมูลจาก ESPN (ฟรี ไม่ต้องใช้คีย์) — cron-job.org สั่งรันทุก 5 นาที ตลอด 24 ชม.

  python live.py --gate   เช็กเร็วๆ ว่าตอนนี้อยู่ในช่วงแมตช์ไหม (ไม่มีแมตช์ = จบทันที ไม่ต้องติดตั้งอะไร)
  python live.py          โพสต์: ก่อนเตะ / 11 ตัวจริง / เริ่มเกม / ประตู / ใบแดง / พักครึ่ง / จบเกม
  DRY_RUN=1 python live.py --event <id>   ทดสอบกับแมตช์ไหนก็ได้ (บันทึกการ์ดไว้ใน output/)
"""

import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, "live_state.json")
NAMES_FILE = os.path.join(BASE, "names_cache.json")   # ชื่อไทยที่ AI ถอดให้ (ชื่อที่ไม่มีใน thai_names.yaml)
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/all"
TEAM_ID = "86"                    # Real Madrid ใน ESPN
PAGE_ID = "498481313357999"       # วินดิสต้า
BKK = timezone(timedelta(hours=7))
BEFORE_MIN = 80                   # เริ่มเฝ้าก่อนเตะกี่นาที
AFTER_MIN = 210                   # เฝ้าต่อหลังเวลาเตะกี่นาที (เผื่อต่อเวลา/ดวลจุดโทษ)
MAX_POSTS_PER_RUN = 3
PHOTO_DIR = os.path.join(BASE, "scorer_photos")   # ภาพคนยิงจาก X (ผู้ใช้สั่ง 2026-12-14)
GOAL_WAIT_MIN = 8                 # รอภาพฉลองประตูจริงจาก X ได้นานสุดกี่นาที (ถ้างานบนเครื่องกำลังเฝ้าแมตช์)

THAI_TEAM = {"Real Madrid": "เรอัล มาดริด"}
THAI_COMP = {
    "esp.1": "ลาลีกา", "uefa.champions": "ยูฟ่า แชมเปียนส์ลีก", "esp.copa_del_rey": "โคปา เดล เรย์",
    "esp.super_cup": "ซูเปอร์ โคปา เด เอสปันญา", "fifa.cwc": "ฟีฟ่า คลับเวิลด์คัพ",
    "uefa.super_cup": "ยูฟ่า ซูเปอร์คัพ", "club.friendly": "กระชับมิตร",
}


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def current_match(now=None):
    """แมตช์ที่เตะในช่วง [ตอนนี้-AFTER_MIN, ตอนนี้+BEFORE_MIN] คืน (event_id, kickoff, league_slug) หรือ None"""
    now = now or datetime.now(timezone.utc)
    events = []
    for q in ("?fixture=true", ""):   # นัดที่จะถึง + นัดที่เพิ่งแข่ง
        try:
            events += get_json(f"{ESPN}/teams/{TEAM_ID}/schedule{q}").get("events", [])
        except Exception as e:
            print(f"(ดึงตารางแข่งไม่ได้: {e})")
    for e in sorted(events, key=lambda e: e["date"]):
        ko = parse_time(e["date"])
        if ko - timedelta(minutes=BEFORE_MIN) <= now <= ko + timedelta(minutes=AFTER_MIN):
            return e["id"], ko, (e.get("league") or {}).get("slug", "")
    return None


# ---------------- ภาพคนยิงจาก X ----------------
# งานบนเครื่อง (Claude + เบราว์เซอร์ที่ล็อกอิน X) วางภาพไว้ใน scorer_photos/ แล้ว push:
#   squad/<slug>.jpg              ภาพนักเตะชุดลงแข่งนัดนั้น ดึงจาก X ก่อนเตะ
#   goal/<event>_<goal id>.jpg    ภาพฉลองประตูจริงจาก X หลังยิง
#   helper.json                   {"event": "...", "until": "ISO"} = งานบนเครื่องกำลังเฝ้าแมตช์นี้อยู่

def photo_slug(name):
    import unicodedata
    a = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", a).strip("-")


def scorer_photo(eid, goal_id, scorer_en):
    """คืน (ภาพ PIL, ชนิด) ชนิด = "goal" (ภาพฉลองจริง) / "squad" (ภาพก่อนเตะ) หรือ (None, None)"""
    from PIL import Image
    for kind, rel in (("goal", f"goal/{eid}_{goal_id}.jpg"), ("squad", f"squad/{photo_slug(scorer_en)}.jpg")):
        f = os.path.join(PHOTO_DIR, rel)
        if (kind == "goal" or scorer_en) and os.path.exists(f):
            try:
                return Image.open(f).convert("RGB"), kind
            except Exception as e:
                print(f"  (เปิดภาพ {rel} ไม่ได้: {e})")
    return None, None


def helper_active(eid, now):
    try:
        h = json.load(open(os.path.join(PHOTO_DIR, "helper.json"), encoding="utf-8"))
        return str(h.get("event")) == str(eid) and now <= parse_time(h["until"])
    except Exception:
        return False


# ---------------- สถานะ ----------------

def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    # เก็บแค่ 20 แมตช์ล่าสุด
    keep = dict(list(state.items())[-20:])
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, indent=1)


# ---------------- อ่านข้อมูลแมตช์ ----------------

_NAMES = None


def names_cache():
    global _NAMES
    if _NAMES is None:
        try:
            with open(NAMES_FILE, encoding="utf-8") as f:
                _NAMES = json.load(f)
        except Exception:
            _NAMES = {}
    return _NAMES


def tname(name):
    """ชื่อทีม/นักเตะ/สนามเป็นภาษาไทย: thai_names.yaml ก่อน แล้วค่อยใช้ชื่อที่ AI ถอดไว้ (names_cache.json)"""
    from autopost import thai_name
    if not name:
        return name
    th = THAI_TEAM.get(name) or thai_name(name)
    if th == name:
        th = names_cache().get(name, name)
    return th


def summary_names(summary, info):
    """ชื่อทุกชื่อที่อาจขึ้นบนการ์ด: ทีม สนาม ผู้ทำประตู/แอสซิสต์/ใบแดง และ 11 ตัวจริง"""
    out = [info["home"]["name"], info["away"]["name"], info["venue"]]
    for k in summary.get("keyEvents") or []:
        for p in k.get("participants") or []:
            out.append(((p.get("athlete") or {}).get("displayName")) or "")
    for r in summary.get("rosters") or []:
        for p in r.get("roster") or []:
            if p.get("starter"):
                out.append(((p.get("athlete") or {}).get("displayName")) or "")
    return [n for n in dict.fromkeys(out) if n]


def prepare_names(summary, info, cfg):
    """ชื่อที่ยังเป็นภาษาอังกฤษ ให้ AI ถอดเป็นไทยแบบที่สื่อกีฬาไทยใช้ครั้งเดียว แล้วจำไว้ใช้ทุกการ์ด"""
    missing = [n for n in summary_names(summary, info) if tname(n) == n]
    if not missing or not os.environ.get("GEMINI_API_KEY"):
        return
    from autopost import ai_gemini
    prompt = (
        "ถอดชื่อเฉพาะด้านฟุตบอลต่อไปนี้เป็นภาษาไทย แบบที่สื่อกีฬาไทย (เช่น สยามกีฬา, เพจบอลไทย) ใช้กันจริง\n"
        "- ชื่อคนให้ถอดตามเสียงภาษาต้นทางของคนนั้น (สเปน/ฝรั่งเศส/โปรตุเกส ฯลฯ) ใส่ทั้งชื่อต้นและนามสกุล\n"
        "- ชื่อสนามให้ถอดเสียงทั้งชื่อ เช่น Emirates Stadium = เอมิเรตส์ สเตเดียม\n"
        "- ห้ามแปลความหมาย ห้ามเติมคำอื่น\n"
        'ตอบเป็น JSON object เท่านั้น {"ชื่ออังกฤษ": "ชื่อไทย", ...}\n\n'
        + "\n".join(missing)
    )
    try:
        got = ai_gemini(prompt, cfg)
    except Exception as e:
        print(f"  (ถอดชื่อไทยไม่ได้: {e})")
        return
    cache = names_cache()
    added = 0
    for en, th in (got or {}).items():
        th = str(th or "").strip()
        if en in missing and re.search(r"[\u0E00-\u0E7F]", th) and not re.search(r"[A-Za-z]", th):
            cache[en] = th
            added += 1
    if added:
        print(f"  ถอดชื่อไทยเพิ่ม {added} ชื่อ")
        with open(NAMES_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=1, sort_keys=True)


def match_info(summary, league_slug):
    comp = summary["header"]["competitions"][0]
    teams = {}
    for c in comp["competitors"]:
        t = c["team"]
        logo = (t.get("logos") or [{}])[0].get("href") or t.get("logo") or \
            f"https://a.espncdn.com/i/teamlogos/soccer/500/{t['id']}.png"
        teams[c["homeAway"]] = {"id": t["id"], "name": t["displayName"], "logo": logo,
                                "short": t.get("shortDisplayName") or "",
                                "score": str(c.get("score") or "0")}
    status = comp["status"]["type"]
    league = summary["header"].get("league") or {}
    slug = league_slug or league.get("slug", "")
    return {
        "home": teams["home"], "away": teams["away"],
        "state": status.get("state"),            # pre / in / post
        "completed": status.get("completed", False),
        "status_name": status.get("name", ""),
        "detail": status.get("shortDetail") or status.get("detail") or "",
        "comp": THAI_COMP.get(slug, league.get("name", "")),
        "slug": slug,
        "venue": ((summary.get("gameInfo") or {}).get("venue") or {}).get("fullName", ""),
        "kickoff": parse_time(comp.get("date") or summary["header"]["competitions"][0]["date"]),
        "madrid_home": teams["home"]["id"] == TEAM_ID,
    }


def score_from_text(text, info):
    """ข้อความ ESPN แบบ 'Goal! AEK Athens 1, Real Madrid 0.' -> (สกอร์เจ้าบ้าน, สกอร์ทีมเยือน) ณ ตอนนั้น"""
    m = re.search(r"(\d+),\s.*?(\d+)\.", text or "")
    if m:
        return m.group(1), m.group(2)
    return info["home"]["score"], info["away"]["score"]


# ---------------- การ์ด ----------------

def fetch_image(url):
    from PIL import Image
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return Image.open(io.BytesIO(r.read())).convert("RGBA")
    except Exception as e:
        print(f"  (โหลดโลโก้ไม่ได้: {e})")
        return None


def draw_logo(img, t, cx, cy, size):
    """วางโลโก้ทีมกึ่งกลางที่ (cx, cy): โลโก้สีเข้มมีวงกลมขาวรองให้เห็นชัด / โหลดไม่ได้ใช้วงกลมอักษรย่อแทน"""
    from PIL import Image, ImageDraw, ImageFont, ImageStat
    logo = fetch_image(t["logo"])
    d = ImageDraw.Draw(img)
    if logo is None:
        r = size // 2
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 235))
        ini = "".join(w[0] for w in re.findall(r"[A-Za-z]+", t["name"]) if w.lower() not in ("fc", "cf", "de"))[:3].upper()
        f = ImageFont.truetype(font_path("SemiBold"), int(size * 0.32))
        d.text((cx, cy), ini or "?", font=f, fill=(30, 30, 60), anchor="mm")
        return
    bbox = logo.getbbox()
    if bbox:
        logo = logo.crop(bbox)          # ตัดขอบใสออก โลโก้ทุกทีมจะได้ขนาดเท่ากันจริง
    logo.thumbnail((size, size), Image.LANCZOS)
    alpha = logo.getchannel("A")
    lum = ImageStat.Stat(logo.convert("L"), mask=alpha.point(lambda a: 255 if a > 128 else 0)).mean[0]
    if lum < 80:                        # โลโก้ดำ/เข้ม บนพื้นมืดจะมองไม่เห็น: วางบนวงกลมขาวขนาดเท่าโลโก้ปกติ
        r = size // 2
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 240))
        logo.thumbnail((int(size * 0.62), int(size * 0.62)), Image.LANCZOS)
    img.alpha_composite(logo, (cx - logo.width // 2, cy - logo.height // 2))


_COMP_LOGO = {}


def comp_logo(info):
    """โลโก้รายการแข่ง (แบบพื้นเข้ม) จาก ESPN — ผู้ใช้สั่ง 2026-12-14: ใช้โลโก้รายการแทนข้อความ ถ้าไม่มีก็ไม่ต้องใส่"""
    slug = info.get("slug") or ""
    if slug not in _COMP_LOGO:
        _COMP_LOGO[slug] = None
        try:
            lg = get_json(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard")["leagues"][0]
            hrefs = [x.get("href") for x in lg.get("logos") or [] if x.get("href")]
            hrefs.sort(key=lambda h: "dark" not in h)
            for h in hrefs:
                im = fetch_image(h)
                if im is not None:
                    _COMP_LOGO[slug] = im
                    break
        except Exception as e:
            print(f"(ไม่มีโลโก้รายการ {slug}: {e})")
    return _COMP_LOGO[slug]


def paste_comp_logo(img, info, x, y, h, anchor="ra"):
    """วางโลโก้รายการสูง h  anchor "ra" = มุมขวาบนอยู่ที่ (x, y), "ma" = กึ่งกลางบน"""
    from PIL import Image
    lg = comp_logo(info)
    if lg is None:
        return
    bb = lg.getbbox()
    lg = lg.crop(bb) if bb else lg
    w = max(1, round(lg.width * h / lg.height))
    if w > h * 2.2:   # โลโก้แนวนอนยาว จำกัดความกว้าง
        w = round(h * 2.2)
        h = max(1, round(lg.height * w / lg.width))
    lg = lg.resize((w, h), Image.LANCZOS)
    left = x - w if anchor == "ra" else x - w // 2
    img.alpha_composite(lg, (left, y))


def font_path(weight):
    return os.path.join(BASE, "fonts", f"NotoSansThai-{weight}.ttf")


def match_keywords(info):
    """คำที่ใช้หาข่าวของแมตช์นี้ (ชื่อทีมคู่แข่ง)"""
    t = info["away"] if info["madrid_home"] else info["home"]
    generic = {"real", "club", "city", "united", "madrid", "football", "sporting", "athletic", "de", "cf", "fc"}
    kw = {t["name"], t.get("short") or ""}
    kw |= {w for w in re.split(r"[\s.]+", t["name"]) if len(w) >= 3 and w.lower() not in generic}
    return [k for k in kw if k]


def match_photo(summary, info, page, cfg, prefer_recap=False):
    """ภาพจากแมตช์จริง คืน (ภาพ PIL, แหล่งภาพ) หรือ (None, None)
    1) ภาพจากบทความสรุปผลของ ESPN (หลังจบเกม)
    2) ภาพข่าวล่าสุดเกี่ยวกับแมตช์นี้จาก Marca / Managing Madrid / AS (ข่าวที่มีชื่อคู่แข่งในพาดหัว)
    3) ภาพจากบทความพรีวิวของ ESPN"""
    import requests
    from PIL import Image
    from autopost import fetch_items, get_photo, UA

    def espn_article_photo(recap_only):
        a = summary.get("article") or {}
        if not a:
            return None
        pub = a.get("published") or ""
        is_recap = a.get("type") == "Recap" or (pub and parse_time(pub) > info["kickoff"])
        if recap_only and not is_recap:
            return None
        for im in sorted(a.get("images") or [], key=lambda i: -(i.get("width") or 0)):
            if (im.get("width") or 0) >= 800 and im.get("url"):
                try:
                    r = requests.get(im["url"], headers=UA, timeout=20)
                    r.raise_for_status()
                    return Image.open(io.BytesIO(r.content)).convert("RGB")
                except Exception:
                    continue
        return None

    ph = espn_article_photo(recap_only=True)
    if ph is not None:
        return ph, "ESPN"

    # ข่าวจากเว็บ (เฉพาะ RSS ตรง ไม่ใช้ Google News) ตั้งแต่ 1 วันก่อนเตะ เลือกข่าวใหม่สุดก่อน
    hours = max((datetime.now(timezone.utc) - info["kickoff"]).total_seconds() / 3600 + 24, 24)
    feeds = [f for f in page.get("feeds", []) if f.get("url")]
    kws = [k.lower() for k in match_keywords(info)]
    try:
        items = fetch_items(dict(page, feeds=feeds, max_age_hours=hours), cfg)
    except Exception as e:
        print(f"  (ดึงข่าวหาภาพไม่ได้: {e})")
        items = []
    checked = 0
    for it in items:
        text = (it["title"] + " " + it.get("summary", "")).lower()
        if not any(k in text for k in kws):
            continue
        checked += 1
        if checked > 6:
            break
        ph = get_photo(it, min_width=900)
        if ph is not None:
            return ph, it["source"]

    ph = espn_article_photo(recap_only=False)
    if ph is not None:
        return ph, "ESPN"
    return None, None


def make_live_card(info, title, lines, score=None, highlight=None, page=None, photo=None, photo_src=None, hero=False):
    """การ์ด 4:5 (2048x2560)
    มีภาพแมตช์: ภาพด้านบน > โลโก้ 2 ทีม + สกอร์ > หัวข้อใหญ่ > รายละเอียด
    ไม่มีภาพ:   โลโก้ใหญ่ + สกอร์ตรงกลาง > หัวข้อใหญ่ > รายละเอียด"""
    from PIL import Image, ImageDraw, ImageFont
    from autopost import paste_brand, fit_headline, cover, sharpen_if_upscaled

    W, H = 2048, 2560
    S = W / 1080
    z = lambda v: round(v * S)
    bold = os.path.join(BASE, "fonts", "NotoSansThai-SemiBold.ttf")
    med = os.path.join(BASE, "fonts", "NotoSansThai-Medium.ttf")
    reg = os.path.join(BASE, "fonts", "NotoSansThai-Regular.ttf")
    gold, white, grey = (212, 175, 55), (255, 255, 255), (185, 190, 205)
    top, bot = (8, 12, 40), (52, 20, 90)       # กรมท่าไล่ม่วง (โทนชุดเยือนมาดริด)
    bg = lambda y: tuple(int(top[i] + (bot[i] - top[i]) * y / H) for i in range(3))

    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=bg(y))
    img = img.convert("RGBA")

    if photo is not None:
        ph_h = z(800) if hero else z(600)   # hero = ภาพคนยิงประตู ใหญ่ขึ้น
        img.paste(sharpen_if_upscaled(cover(photo, W, ph_h, 0.3 if hero else 0.35), photo.width).convert("RGBA"), (0, 0))
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shade)
        for y in range(0, z(170)):                     # เงาด้านบนให้โลโก้เพจอ่านชัด
            sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(150 * (1 - y / z(170)))))
        fade = int(ph_h * 0.6)
        for y in range(fade, ph_h + 1):                # ไล่ภาพลงเป็นพื้นหลัง
            a = int(255 * ((y - fade) / (ph_h - fade)) ** 1.3)
            sd.line([(0, y), (W, y)], fill=bg(y) + (a,))
        img = Image.alpha_composite(img, shade)
        cy, logo_size, score_size, name_size = z(665), z(150), z(120), z(30)
        divider = z(830)
        if hero:
            cy, logo_size, score_size, name_size = z(850), z(110), z(105), 0
            divider = z(940)
    else:
        cy, logo_size, score_size, name_size = z(380), z(250), z(150), z(36)
        divider = z(700)

    if page:
        paste_brand(img, page, z(60), z(50), z(58), S)
    d = ImageDraw.Draw(img)
    paste_comp_logo(img, info, W - z(60), z(40), z(80))
    d = ImageDraw.Draw(img)

    # โลโก้ + สกอร์
    off = z(260) if hero else z(200) if photo is not None else z(230)
    for side, cx in (("home", off), ("away", W - off)):
        t = info[side]
        draw_logo(img, t, cx, cy, logo_size)
        if not name_size:
            continue
        f_team = ImageFont.truetype(bold, name_size)
        nm = tname(t["name"])
        while f_team.getlength(nm) > z(380) and f_team.size > z(20):
            f_team = ImageFont.truetype(bold, f_team.size - 2)
        d.text((cx, cy + logo_size // 2 + z(18)), nm, font=f_team, fill=white, anchor="ma")
    if score:
        f_score = ImageFont.truetype(bold, score_size)
        d.text((W // 2, cy), f"{score[0]} - {score[1]}", font=f_score, fill=white, anchor="mm")
    else:
        f_vs = ImageFont.truetype(bold, int(score_size * 0.6))
        d.text((W // 2, cy), "VS", font=f_vs, fill=gold, anchor="mm")

    # หัวข้อใหญ่
    y = divider
    d.line([(z(60), y), (W - z(60), y)], fill=gold, width=z(4))
    f_t, t_lines, size = fit_headline(title, bold, W - z(120), 1 if hero else 2,
                                      z(90) if hero else z(100) if photo is not None else z(110), z(56))
    y += z(36)
    if 0 < len(lines) <= 8:   # จัดหัวข้อ+รายละเอียดให้อยู่กลางพื้นที่ ไม่ให้ด้านล่างโล่ง
        ls = z(50) if len(lines) <= 4 else z(42)
        block = len(t_lines) * int(size * 1.3) + z(20) + len(lines) * int(ls * 1.45)
        y += max(0, (H - z(110) - y - block) // 2)
    for ln in t_lines:
        d.text((W // 2, y), ln, font=f_t, fill=highlight or gold, anchor="ma")
        y += int(size * 1.3)

    # รายละเอียด
    y += z(20)
    n = len(lines)
    size = z(50) if n <= 4 else z(42) if n <= 8 else z(34)
    avail = H - z(110) - y
    rows = (n + 1) // 2 if n > 8 else n
    size = max(min(size, int(avail / (max(rows, 1) * 1.45))), z(22))
    f_l = ImageFont.truetype(med, size)
    if n > 8:   # รายชื่อยาว (11 ตัวจริง) แบ่ง 2 คอลัมน์
        half = (n + 1) // 2
        for x, col in ((z(90), lines[:half]), (W // 2 + z(20), lines[half:])):
            yy = y
            for ln in col:
                d.text((x, yy), ln, font=f_l, fill=white)
                yy += int(size * 1.45)
    else:
        for ln in lines:
            f = f_l
            while f.getlength(ln) > W - z(120) and f.size > z(22):
                f = ImageFont.truetype(med, f.size - 2)
            d.text((W // 2, y), ln, font=f, fill=white, anchor="ma")
            y += int(size * 1.45)

    # ไม่ใส่ที่มาและวันเวลาบนการ์ด (ผู้ใช้สั่ง 2026-12-10: คนดูเกมอยู่แล้ว)

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0, optimize=True)
    return buf.getvalue()


# ---------------- การ์ด 11 ตัวจริง (ผังแผนการเล่น) ----------------

ROW_OF = {
    "G": 0,
    "CD": 1, "CD-L": 1, "CD-R": 1, "LB": 1, "RB": 1, "LWB": 1, "RWB": 1, "D": 1, "SW": 1,
    "DM": 2, "DM-L": 2, "DM-R": 2, "CM": 2, "CM-L": 2, "CM-R": 2, "LM": 2, "RM": 2, "M": 2,
    "AM": 3, "AM-L": 3, "AM-R": 3, "LW": 3, "RW": 3,
    "F": 4, "CF": 4, "CF-L": 4, "CF-R": 4, "LF": 4, "RF": 4, "ST": 4,
}


def side_of(pos):
    """ซ้าย(-) / กลาง(0) / ขวา(+) ของตำแหน่ง มองจากหลังทีมที่บุกขึ้นด้านบน"""
    if pos in ("LB", "LWB", "LM", "LW", "LF"):
        return -2
    if pos in ("RB", "RWB", "RM", "RW", "RF"):
        return 2
    if pos.endswith("-L"):
        return -1
    if pos.endswith("-R"):
        return 1
    return 0


def short_name(en, th):
    """ชื่อสั้นบนการ์ด: ปกติใช้นามสกุล แต่ถ้านามสกุลเป็นคำกลางๆ (Junior, Silva, Díaz…) ใช้ชื่อต้น"""
    from autopost import _COMMON, norm_name
    parts_en, parts_th = norm_name(en).split(), th.split()
    if len(parts_th) > 1 and parts_en and parts_en[-1] in _COMMON:
        return parts_th[0]
    return parts_th[-1]


def madrid_xi(summary):
    """[{name, short, jersey, pos}] 11 ตัวจริง + แผน หรือ None"""
    for r in summary.get("rosters") or []:
        if r["team"]["id"] == TEAM_ID:
            xi = [p for p in r.get("roster", []) if p.get("starter")]
            if len(xi) < 11:
                return None
            out = []
            for p in xi:
                a = p["athlete"]
                th = tname(a["displayName"])
                short = short_name(a["displayName"], th) if th != a["displayName"] else \
                    (a.get("lastName") or a.get("shortName") or th)
                out.append({"name": th, "short": short, "jersey": p.get("jersey", ""),
                            "pos": (p.get("position") or {}).get("abbreviation", "M"),
                            "place": int(p.get("formationPlace") or 0)})
            return r.get("formation") or "", out
    return None


def make_lineup_card(info, formation, xi, page, photo=None, photo_src=None):
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    from autopost import paste_brand, cover

    W, H = 2048, 2560
    S = W / 1080
    z = lambda v: round(v * S)
    semi = os.path.join(BASE, "fonts", "NotoSansThai-SemiBold.ttf")
    reg = os.path.join(BASE, "fonts", "NotoSansThai-Regular.ttf")
    gold, white = (212, 175, 55), (255, 255, 255)

    # พื้นหลัง: ภาพแมตช์เบลอมืด หรือไล่สีกรมท่า
    if photo is not None:
        img = cover(photo, W, H, 0.3).filter(ImageFilter.GaussianBlur(z(14))).convert("RGBA")
        img = Image.alpha_composite(img, Image.new("RGBA", (W, H), (6, 10, 30, 200)))
    else:
        img = Image.new("RGBA", (W, H), (10, 14, 40, 255))
    d = ImageDraw.Draw(img)

    paste_brand(img, page, z(60), z(50), z(58), S)
    paste_comp_logo(img, info, W - z(60), z(40), z(80))
    d = ImageDraw.Draw(img)
    f_title = ImageFont.truetype(semi, z(88))
    d.text((W // 2, z(150)), "11 ตัวจริง", font=f_title, fill=white, anchor="ma")
    f_sub = ImageFont.truetype(reg, z(38))
    opp = tname(opponent(info)["name"])
    sub = f"พบ {opp}" + (f"  •  แผน {formation}" if formation else "")
    d.text((W // 2, z(262)), sub, font=f_sub, fill=gold, anchor="ma")

    # สนาม
    x0, x1, y0, y1 = z(70), W - z(70), z(340), H - z(130)
    line = (255, 255, 255, 70)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.rounded_rectangle([x0, y0, x1, y1], radius=z(24), fill=(22, 74, 48, 200))
    img = Image.alpha_composite(img, ov)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for i in range(1, 8, 2):   # แถบหญ้าอ่อนๆ
        yy = y0 + (y1 - y0) * i // 8
        od.rectangle([x0 + z(3), yy, x1 - z(3), yy + (y1 - y0) // 8], fill=(255, 255, 255, 12))
    od.rounded_rectangle([x0, y0, x1, y1], radius=z(24), outline=line, width=z(3))
    midy = (y0 + y1) // 2
    od.line([(x0, midy), (x1, midy)], fill=line, width=z(3))
    od.ellipse([W // 2 - z(110), midy - z(110), W // 2 + z(110), midy + z(110)], outline=line, width=z(3))
    bw, bh = z(420), z(150)
    od.rectangle([W // 2 - bw // 2, y1 - bh, W // 2 + bw // 2, y1], outline=line, width=z(3))
    od.rectangle([W // 2 - bw // 2, y0, W // 2 + bw // 2, y0 + bh], outline=line, width=z(3))
    img = Image.alpha_composite(img, ov)
    d = ImageDraw.Draw(img)

    # จัดแถว: ประตู (ล่าง) -> กองหน้า (บน)
    rows = {}
    for p in xi:
        rows.setdefault(ROW_OF.get(p["pos"], 2), []).append(p)
    keys = sorted(rows)
    n = len(keys)
    f_num = ImageFont.truetype(semi, z(40))
    r = z(46)
    for idx, k in enumerate(keys):
        y = y1 - z(110) - (y1 - y0 - z(230)) * idx // max(n - 1, 1)
        ps = sorted(rows[k], key=lambda p: (side_of(p["pos"]), p["place"]))
        m = len(ps)
        for j, p in enumerate(ps):
            x = x0 + (x1 - x0) * (j + 1) // (m + 1)
            d.ellipse([x - r, y - r, x + r, y + r], fill=white, outline=gold, width=z(4))
            d.text((x, y), str(p["jersey"]), font=f_num, fill=(12, 18, 50), anchor="mm")
            f_nm = ImageFont.truetype(semi, z(34))
            while f_nm.getlength(p["short"]) > (x1 - x0) / (m + 0.4) and f_nm.size > z(20):
                f_nm = ImageFont.truetype(semi, f_nm.size - 2)
            d.text((x, y + r + z(10)), p["short"], font=f_nm, fill=white, anchor="ma",
                   stroke_width=z(2), stroke_fill=(0, 0, 0))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0, optimize=True)
    return buf.getvalue()


# ---------------- การ์ดจบเกม (ภาพเต็ม + กล่องสกอร์) ----------------

def team_scorers(events, team_name):
    out = []
    for k in events:
        if not k.get("scoringPlay"):
            continue
        txt = k.get("text") or ""
        own = "own" in (k.get("type") or {}).get("type", "") or "Own Goal" in txt
        team = (k.get("team") or {}).get("displayName", "")
        if (team == team_name) == own:   # ทำเข้าประตูตัวเอง นับให้อีกฝั่ง
            continue
        en = [p["athlete"]["displayName"] for p in k.get("participants") or []]
        nm = ""
        if en:
            th = tname(en[0])
            nm = short_name(en[0], th) if th != en[0] else en[0].split()[-1]
        minute = (k.get("clock") or {}).get("displayValue", "")
        tag = " (OG)" if own else " (P)" if "penalty" in txt.lower() else ""
        out.append(f"{nm} {minute}{tag}".strip())
    return out


def make_ft_card(info, events, title, page, photo, photo_src, result_color=None):
    from PIL import Image, ImageDraw, ImageFont
    from autopost import paste_brand, cover, sharpen_if_upscaled

    W, H = 2048, 2560
    S = W / 1080
    z = lambda v: round(v * S)
    semi = os.path.join(BASE, "fonts", "NotoSansThai-SemiBold.ttf")
    med = os.path.join(BASE, "fonts", "NotoSansThai-Medium.ttf")
    reg = os.path.join(BASE, "fonts", "NotoSansThai-Regular.ttf")
    gold, white = (212, 175, 55), (255, 255, 255)

    hs = team_scorers(events, info["home"]["name"])
    as_ = team_scorers(events, info["away"]["name"])
    rows = max(len(hs), len(as_), 1)
    f_sc = ImageFont.truetype(med, z(32) if rows <= 4 else z(26))
    row_h = int(f_sc.size * 1.4)
    panel_h = z(420) + rows * row_h
    py0, py1 = H - z(60) - panel_h, H - z(60)

    img = sharpen_if_upscaled(cover(photo, W, H, 0.25), photo.width).convert("RGBA")
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    for y in range(0, z(150)):
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(110 * (1 - y / z(150)))))
    start = py0 - z(200)
    for y in range(start, H):
        a = min(int(200 * ((y - start) / (py1 - start)) ** 1.2), 200)
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    sd.rounded_rectangle([z(50), py0, W - z(50), py1], radius=z(26),
                         fill=(10, 14, 34, 170), outline=(255, 255, 255, 90), width=z(2))
    img = Image.alpha_composite(img, sh)
    paste_brand(img, page, z(60), z(50), z(58), S)
    d = ImageDraw.Draw(img)

    paste_comp_logo(img, info, W // 2, py0 + z(22), z(62), anchor="ma")
    d = ImageDraw.Draw(img)
    cy = py0 + z(175)
    for side, cx in (("home", z(230)), ("away", W - z(230))):
        t = info[side]
        draw_logo(img, t, cx, cy, z(150))
        f_t = ImageFont.truetype(semi, z(28))
        nm = tname(t["name"])
        while f_t.getlength(nm) > z(330) and f_t.size > z(18):
            f_t = ImageFont.truetype(semi, f_t.size - 2)
        d.text((cx, cy + z(92)), nm, font=f_t, fill=white, anchor="ma")
    f_score = ImageFont.truetype(semi, z(130))
    d.text((W // 2, cy - z(10)), f"{info['home']['score']} - {info['away']['score']}",
           font=f_score, fill=white, anchor="mm")
    f_ft = ImageFont.truetype(semi, z(34))
    d.text((W // 2, cy + z(80)), title, font=f_ft, fill=result_color or gold, anchor="ma")

    y = py0 + z(380)
    d.line([(z(110), y - z(20)), (W - z(110), y - z(20))], fill=(255, 255, 255), width=1)
    for i in range(rows):
        if i < len(hs):
            d.text((z(110), y), hs[i], font=f_sc, fill=white)
        if i < len(as_):
            d.text((W - z(110), y), as_[i], font=f_sc, fill=white, anchor="ra")
        y += row_h

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0, optimize=True)
    return buf.getvalue()


# ---------------- สร้างโพสต์จากเหตุการณ์ ----------------

def vs_line(info):
    return f"{tname(info['home']['name'])} vs {tname(info['away']['name'])}"


def opponent(info):
    return info["away"] if info["madrid_home"] else info["home"]


def build_posts(summary, info, done, first_seen, ft_seen=None, meta=None):
    """คืนรายการ (key, title, lines, score, highlight, caption) ที่ยังไม่เคยโพสต์ เรียงตามเวลา"""
    out = []
    now = datetime.now(timezone.utc)
    started = info["state"] in ("in", "post")
    ko_th = info["kickoff"].astimezone(BKK)
    opp = tname(opponent(info)["name"])
    cur = (info["home"]["score"], info["away"]["score"])

    # ก่อนเตะ
    if "preview" not in done and not started:
        when = "คืนนี้" if ko_th.hour >= 18 or ko_th.hour < 6 else "วันนี้"
        lines = []          # เวลาเตะ/รายการ บอกในแคปชัน (รายการแข่งใช้โลโก้บนการ์ด)
        if info["venue"]:
            lines.append(f"สนาม {tname(info['venue'])}")
        cap = (f"⚪️ {when}ราชันชุดขาวลงสนาม! {vs_line(info)}\n"
               f"🏆 {info['comp']}\n⏰ {ko_th:%H:%M} น. (เวลาไทย)\n\nเชียร์สดไปด้วยกัน อัปเดตสกอร์ที่เพจนี้ตลอดเกม 🔥")
        out.append(("preview", "แมตช์เดย์!", lines, None, None, cap))

    # 11 ตัวจริง
    lu = madrid_xi(summary)
    if lu and "lineup" not in done and (not started or now - info["kickoff"] < timedelta(minutes=10)):
        formation, xi = lu
        title = f"11 ตัวจริง ({formation})" if formation else "11 ตัวจริง"
        cap = (f"📋 11 ตัวจริง เรอัล มาดริด พบ {opp}" + (f" (แผน {formation})" if formation else "") + "\n\n"
               + "\n".join(f"{p['jersey']}. {p['name']}" for p in xi))
        out.append(("lineup", title, [p["name"] for p in xi], None, None, cap))

    # เหตุการณ์ระหว่างเกม
    events = summary.get("keyEvents") or []
    goals = [k for k in events if k.get("scoringPlay")]
    late = first_seen is not None and started and first_seen > info["kickoff"] + timedelta(minutes=10)
    for k in events:
        typ = (k.get("type") or {}).get("type", "")
        key = f"{typ}:{k.get('id')}"
        if key in done:
            continue
        minute = (k.get("clock") or {}).get("displayValue", "")
        team = (k.get("team") or {}).get("displayName", "")
        people = [tname(p["athlete"]["displayName"]) for p in k.get("participants") or []]
        if typ == "kickoff" and (k.get("period") or {}).get("number", 1) == 1:
            if now - info["kickoff"] > timedelta(minutes=20):
                done.append(key)   # เริ่มไปนานแล้ว ไม่ต้องโพสต์
                continue
            cap = f"🔥 เริ่มแล้ว! {vs_line(info)}\n🏆 {info['comp']}\n\nHala Madrid! ⚪️"
            out.append((key, "เริ่มเกมแล้ว!", [], ("0", "0"), None, cap))
        elif k.get("scoringPlay"):
            if late and k is not goals[-1]:
                done.append(key)   # ระบบเพิ่งเจอแมตช์ช้า โพสต์แค่ประตูล่าสุด
                continue
            sc = score_from_text(k.get("text"), info)
            own = "own" in typ or "Own Goal" in (k.get("text") or "")
            pen = "penalty" in typ or "penalty" in (k.get("text") or "").lower()
            mad = (team == "Real Madrid") != own
            scorer = people[0] if people else ""
            lines = [f"{scorer} {minute}".strip()]
            if own:
                lines = [f"{scorer} (ทำเข้าประตูตัวเอง) {minute}".strip()]
            elif pen:
                lines = [f"{scorer} (จุดโทษ) {minute}".strip()]
            if len(people) > 1 and not own and not pen:
                lines.append(f"แอสซิสต์: {people[1]}")
            if mad:
                title, hl = "GOAL! เรอัล มาดริด", (255, 255, 255)
                cap = f"⚽️ GOAOOOL!! {lines[0]}\n\n{score_line(info, sc)}\n\nHala Madrid! ⚪️🔥"
            else:
                title, hl = f"{opp} ได้ประตู", (255, 120, 120)
                cap = f"😩 {opp} ได้ประตู — {lines[0]}\n\n{score_line(info, sc)}\n\nสู้ต่อ ราชันชุดขาว! ⚪️"
            if len(lines) > 1:
                cap = cap.replace("\n\n", f"\n🅰️ {lines[1][len('แอสซิสต์: '):]}\n\n", 1)
            out.append((key, title, lines, sc, hl, cap))
            if meta is not None:
                parts = k.get("participants") or []
                meta[key] = {"goal_id": k.get("id"), "mad": mad,
                             "scorer_en": parts[0]["athlete"]["displayName"] if parts and not own else ""}
        elif typ == "red-card":
            who = f"{people[0]} ({tname(team)})" if people else tname(team)
            cap = f"🟥 ใบแดง! {who} นาที {minute}\n\n{score_line(info, cur)}"
            out.append((key, "ใบแดง!", [who, f"นาที {minute}"], cur, (255, 90, 90), cap))
        elif typ == "halftime":
            sc = halftime_score(events, k, info)
            cap = f"⏸ จบครึ่งแรก\n\n{score_line(info, sc)}\n\n{scorers_text(events, k)}".strip()
            out.append((key, "จบครึ่งแรก", scorer_lines(events, k) or [], sc, None, cap))

    # จบเกม
    recap = (summary.get("article") or {}).get("type") == "Recap"
    ft_wait = info["completed"] and not recap and ft_seen is not None and \
        now - ft_seen < timedelta(minutes=25)
    if ft_wait:
        print("จบเกมแล้ว รอภาพสรุปผลจาก ESPN (ไม่เกิน 25 นาที)")
    if info["completed"] and "fulltime" not in done and not ft_wait:
        mad, opp_sc = (cur[0], cur[1]) if info["madrid_home"] else (cur[1], cur[0])
        res = "ชนะ" if int(mad) > int(opp_sc) else "เสมอ" if mad == opp_sc else "แพ้"
        if "PEN" in info["status_name"] or "Pens" in info["detail"]:
            res = "จบเกม (ดวลจุดโทษ)"
        title = {"ชนะ": "จบเกม: มาดริดชนะ!", "เสมอ": "จบเกม: เสมอ", "แพ้": "จบเกม: มาดริดแพ้"}.get(res, res)
        emoji = {"ชนะ": "🏆", "เสมอ": "🤝", "แพ้": "💔"}.get(res, "⏱")
        cap = f"{emoji} {title}\n\n{score_line(info, cur)}\n🏆 {info['comp']}\n\n{scorers_text(events)}".strip()
        out.append(("fulltime", title, scorer_lines(events) or [], cur,
                    (255, 255, 255) if res == "ชนะ" else None, cap))
    return out


def score_line(info, sc):
    return f"{tname(info['home']['name'])} {sc[0]} - {sc[1]} {tname(info['away']['name'])}"


def halftime_score(events, ht, info):
    sc = ("0", "0")
    for k in events:
        if k is ht:
            break
        if k.get("scoringPlay"):
            sc = score_from_text(k.get("text"), info)
    return sc


def scorer_lines(events, upto=None):
    out = []
    for k in events:
        if k is upto:
            break
        if k.get("scoringPlay"):
            people = [tname(p["athlete"]["displayName"]) for p in k.get("participants") or []]
            team = tname((k.get("team") or {}).get("displayName", ""))
            minute = (k.get("clock") or {}).get("displayValue", "")
            out.append(f"{people[0] if people else team} {minute} ({team})")
    return out[:10]


def scorers_text(events, upto=None):
    lines = scorer_lines(events, upto)
    return ("⚽️ ผู้ทำประตู\n" + "\n".join(lines)) if lines else ""


# ---------------- main ----------------

def main():
    args = sys.argv[1:]
    if "--gate" in args:
        m = current_match()
        print(f"match={'yes' if m else 'no'}" + (f" event={m[0]} kickoff={m[1]:%Y-%m-%d %H:%M}Z" if m else ""))
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a") as f:
                f.write(f"match={'yes' if m else 'no'}\n")
        return

    import yaml
    from autopost import load_tokens, post_photo, share_to_story, OUTPUT_DIR

    if "--squad" in args:   # สำหรับงานบนเครื่อง: รายชื่อนักเตะมาดริดของนัด + ชื่อไฟล์ภาพที่ต้องวาง
        eid = args[args.index("--squad") + 1] if len(args) > args.index("--squad") + 1 else (current_match() or [None])[0]
        sm = get_json(f"{ESPN}/summary?event={eid}")
        for r in sm.get("rosters") or []:
            if (r.get("team") or {}).get("id") != TEAM_ID:
                continue
            for p in r.get("roster") or []:
                n = (p.get("athlete") or {}).get("displayName", "")
                pos = (p.get("position") or {}).get("abbreviation", "")
                print(f"{'XI ' if p.get('starter') else 'sub'} {pos:4} {n} -> squad/{photo_slug(n)}.jpg")
        return
    if "--preview" in args:  # python live.py --preview <ภาพ.jpg> <event>  ดูการ์ดประตูก่อนวางภาพ
        jpg, eid = args[args.index("--preview") + 1], args[args.index("--preview") + 2]
        from PIL import Image
        info = match_info(get_json(f"{ESPN}/summary?event={eid}"), "")
        with open(os.path.join(BASE, "config.yaml"), encoding="utf-8") as f:
            pg = dict(yaml.safe_load(f)["pages"][PAGE_ID], id=PAGE_ID)
        card = make_live_card(info, "GOAL! เรอัล มาดริด", ["ชื่อคนยิง 45'", "แอสซิสต์: ชื่อ"], ("1", "0"),
                              (255, 255, 255), pg, Image.open(jpg).convert("RGB"), "X", hero=True)
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        out = os.path.join(OUTPUT_DIR, "preview_goal.jpg")
        open(out, "wb").write(card)
        print(out)
        return

    if "--event" in args:
        eid, slug = args[args.index("--event") + 1], ""
    else:
        m = current_match()
        if not m:
            print("ตอนนี้ไม่มีแมตช์ของเรอัล มาดริด")
            return
        eid, _, slug = m

    summary = get_json(f"{ESPN}/summary?event={eid}")
    info = match_info(summary, slug)
    print(f"{vs_line(info)} | {info['comp']} | {info['detail']} | {info['home']['score']}-{info['away']['score']}")

    with open(os.path.join(BASE, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    page = dict(cfg["pages"][PAGE_ID], id=PAGE_ID)
    tags = " ".join(page.get("hashtags") or [])

    state = load_state()
    st = state.setdefault(eid, {"done": [], "first_seen": datetime.now(timezone.utc).isoformat()})
    first_seen = parse_time(st["first_seen"])
    done = st["done"]
    test = "--event" in args
    if test:   # ทดสอบย้อนหลัง: ทำเหมือนเฝ้ามาตั้งแต่ก่อนเตะ แสดงทุกเหตุการณ์
        first_seen, done = info["kickoff"] - timedelta(minutes=60), []

    if info["completed"] and "ft_seen" not in st:
        st["ft_seen"] = datetime.now(timezone.utc).isoformat()
    ft_seen = None if test else parse_time(st["ft_seen"]) if "ft_seen" in st else None
    meta = {}
    posts = build_posts(summary, info, done, first_seen, ft_seen, meta)
    if posts:   # มีอะไรจะโพสต์: ถอดชื่อที่ยังเป็นภาษาอังกฤษเป็นไทยก่อน แล้วสร้างข้อความใหม่
        before = len(names_cache())
        prepare_names(summary, info, cfg)
        if len(names_cache()) != before:
            posts = build_posts(summary, info, done, first_seen, ft_seen, meta)
    if len(posts) > MAX_POSTS_PER_RUN and not test:
        # ค้างเยอะ (เช่นระบบล่ม) — โพสต์เฉพาะล่าสุด ที่เหลือข้าม
        for p in posts[:-MAX_POSTS_PER_RUN]:
            done.append(p[0])
        posts = posts[-MAX_POSTS_PER_RUN:]

    tokens = {} if os.environ.get("DRY_RUN") == "1" else load_tokens()
    token = tokens.get(PAGE_ID)
    dry = not token
    if dry:
        print("== โหมดทดสอบ: ไม่โพสต์จริง ==")
        os.makedirs(OUTPUT_DIR, exist_ok=True)

    photo = src = None
    if posts:
        photo, src = match_photo(summary, info, page, cfg)
        print(f"ภาพแมตช์: {src or 'ไม่พบ — ใช้การ์ดโลโก้'}")
    now = datetime.now(timezone.utc)
    seen = st.setdefault("seen", {})
    for key, title, lines, score, hl, cap in posts:
        print(f"\n[{key}] {title} | {' / '.join(lines)}")
        g = meta.get(key)
        if g and g["mad"]:   # ประตูมาดริด: ใช้ภาพคนยิงจาก X
            seen.setdefault(key, now.isoformat())
            sp, kind = scorer_photo(eid, g["goal_id"], g["scorer_en"])
            waited = now - parse_time(seen[key])
            if kind != "goal" and not test and helper_active(eid, now) and waited < timedelta(minutes=GOAL_WAIT_MIN):
                print(f"  รอภาพฉลองประตูจริงจาก X ({int(waited.total_seconds() // 60)}/{GOAL_WAIT_MIN} นาที)")
                save_state(state)
                break   # รอประตูนี้ก่อน โพสต์ที่ตามมาจะได้ไม่ขึ้นก่อน
            if sp is not None:
                print(f"  ภาพคนยิงจาก X: {'ภาพฉลองประตูจริง' if kind == 'goal' else 'ภาพก่อนเตะ'} ({g['scorer_en']})")
                card = make_live_card(info, title, lines, score, hl, page, sp, "X", hero=True)
            else:
                print(f"  ไม่มีภาพคนยิง ({g['scorer_en'] or '-'}) ใช้ภาพแมตช์")
                card = make_live_card(info, title, lines, score, hl, page, photo, src)
        elif key == "lineup" and madrid_xi(summary):
            formation, xi = madrid_xi(summary)
            card = make_lineup_card(info, formation, xi, page, photo, src)
        elif key == "fulltime" and photo is not None:
            card = make_ft_card(info, summary.get("keyEvents") or [], title, page, photo, src, hl)
        else:
            card = make_live_card(info, title, lines, score, hl, page, photo, src)
        message = f"{cap}\n\n{tags} #{re.sub(r'[^A-Za-z]', '', opponent(info)['name'])}"
        if dry:
            base = os.path.join(OUTPUT_DIR, f"live_{eid}_{re.sub(r'[^A-Za-z0-9]', '_', key)}")
            with open(base + ".jpg", "wb") as f:
                f.write(card)
            with open(base + ".txt", "w", encoding="utf-8") as f:
                f.write(message)
            print(message)
            if test:
                continue
        else:
            try:
                res = post_photo(PAGE_ID, token, message, card)
                print(f"  ✓ โพสต์แล้ว id={res.get('post_id') or res.get('id')}")
            except Exception as e:
                print(f"  ✗ โพสต์ไม่สำเร็จ: {e}")
                continue
        done.append(key)
        save_state(state)
        if not dry:
            share_to_story(page, PAGE_ID, token, card)

    if not test:
        save_state(state)


if __name__ == "__main__":
    main()
