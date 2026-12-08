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
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/all"
TEAM_ID = "86"                    # Real Madrid ใน ESPN
PAGE_ID = "498481313357999"       # วินดิสต้า
BKK = timezone(timedelta(hours=7))
BEFORE_MIN = 80                   # เริ่มเฝ้าก่อนเตะกี่นาที
AFTER_MIN = 210                   # เฝ้าต่อหลังเวลาเตะกี่นาที (เผื่อต่อเวลา/ดวลจุดโทษ)
MAX_POSTS_PER_RUN = 3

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

def tname(name):
    return THAI_TEAM.get(name, name)


def match_info(summary, league_slug):
    comp = summary["header"]["competitions"][0]
    teams = {}
    for c in comp["competitors"]:
        t = c["team"]
        logo = (t.get("logos") or [{}])[0].get("href") or t.get("logo") or \
            f"https://a.espncdn.com/i/teamlogos/soccer/500/{t['id']}.png"
        teams[c["homeAway"]] = {"id": t["id"], "name": t["displayName"], "logo": logo,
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
        "venue": ((summary.get("gameInfo") or {}).get("venue") or {}).get("fullName", ""),
        "kickoff": parse_time(comp.get("date") or summary["header"]["competitions"][0]["date"]),
        "madrid_home": teams["home"]["id"] == TEAM_ID,
    }


def madrid_lineup(summary):
    for r in summary.get("rosters") or []:
        if r["team"]["id"] == TEAM_ID:
            xi = [p for p in r.get("roster", []) if p.get("starter")]
            if len(xi) >= 11:
                return r.get("formation") or "", [p["athlete"]["displayName"] for p in xi]
    return None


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


def make_live_card(info, title, lines, score=None, highlight=None, page=None):
    """การ์ด 4:5 (2048x2560): โลโก้ 2 ทีม + สกอร์ตรงกลาง, หัวข้อใหญ่, รายละเอียดด้านล่าง"""
    from PIL import Image, ImageDraw, ImageFont
    from autopost import paste_brand, fit_headline

    W, H = 2048, 2560
    S = W / 1080
    z = lambda v: round(v * S)
    bold = os.path.join(BASE, "fonts", "Kanit-Bold.ttf")
    reg = os.path.join(BASE, "fonts", "Kanit-Regular.ttf")
    gold, white, grey = (212, 175, 55), (255, 255, 255), (185, 190, 205)

    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    top, bot = (8, 12, 40), (52, 20, 90)       # กรมท่าไล่ม่วง (โทนชุดเยือนมาดริด)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    img = img.convert("RGBA")
    if page:
        paste_brand(img, page, z(60), z(50), z(58), S)
    d = ImageDraw.Draw(img)

    f_comp = ImageFont.truetype(reg, z(34))
    d.text((W - z(60), z(62)), info["comp"], font=f_comp, fill=gold, anchor="ra")

    # โลโก้ + สกอร์
    cy, logo_size = z(380), z(250)
    for side, cx in (("home", z(230)), ("away", W - z(230))):
        t = info[side]
        logo = fetch_image(t["logo"])
        if logo is not None:
            logo.thumbnail((logo_size, logo_size), Image.LANCZOS)
            img.alpha_composite(logo, (cx - logo.width // 2, cy - logo.height // 2))
        f_team = ImageFont.truetype(bold, z(36))
        nm = tname(t["name"])
        while f_team.getlength(nm) > z(380) and f_team.size > z(22):
            f_team = ImageFont.truetype(bold, f_team.size - 2)
        d.text((cx, cy + logo_size // 2 + z(30)), nm, font=f_team, fill=white, anchor="ma")
    if score:
        f_score = ImageFont.truetype(bold, z(150))
        d.text((W // 2, cy), f"{score[0]} - {score[1]}", font=f_score, fill=white, anchor="mm")
    else:
        f_vs = ImageFont.truetype(bold, z(90))
        d.text((W // 2, cy), "VS", font=f_vs, fill=gold, anchor="mm")

    # หัวข้อใหญ่
    y = z(700)
    d.line([(z(60), y), (W - z(60), y)], fill=gold, width=z(4))
    f_t, t_lines, size = fit_headline(title, bold, W - z(120), 2, z(110), z(60))
    y += z(50)
    for ln in t_lines:
        d.text((W // 2, y), ln, font=f_t, fill=highlight or gold, anchor="ma")
        y += int(size * 1.3)

    # รายละเอียด
    y += z(30)
    n = len(lines)
    size = z(50) if n <= 4 else z(42) if n <= 8 else z(34)
    avail = H - z(140) - y
    rows = (n + 1) // 2 if n > 8 else n
    size = max(min(size, int(avail / (max(rows, 1) * 1.45))), z(24))
    f_l = ImageFont.truetype(bold, size)
    if n > 8:   # รายชื่อยาว (11 ตัวจริง) แบ่ง 2 คอลัมน์
        half = (n + 1) // 2
        cols = [(z(90), lines[:half]), (W // 2 + z(20), lines[half:])]
        for x, col in cols:
            yy = y
            for ln in col:
                d.text((x, yy), ln, font=f_l, fill=white)
                yy += int(size * 1.45)
    else:
        for ln in lines:
            while f_l.getlength(ln) > W - z(120) and f_l.size > z(26):
                f_l = ImageFont.truetype(bold, f_l.size - 2)
            d.text((W // 2, y), ln, font=f_l, fill=white, anchor="ma")
            y += int(f_l.size * 1.45)

    f_foot = ImageFont.truetype(reg, z(28))
    ko = info["kickoff"].astimezone(BKK)
    d.text((z(60), H - z(80)), f"ข้อมูล: ESPN • {info['venue']}"[:70], font=f_foot, fill=grey)
    d.text((W - z(60), H - z(80)), ko.strftime("%d/%m/%Y"), font=f_foot, fill=grey, anchor="ra")

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0, optimize=True)
    return buf.getvalue()


# ---------------- สร้างโพสต์จากเหตุการณ์ ----------------

def vs_line(info):
    return f"{tname(info['home']['name'])} vs {tname(info['away']['name'])}"


def opponent(info):
    return info["away"] if info["madrid_home"] else info["home"]


def build_posts(summary, info, done, first_seen):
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
        lines = [f"เตะ {ko_th:%H:%M} น. (เวลาไทย)", info["comp"]]
        if info["venue"]:
            lines.append(f"สนาม {info['venue']}")
        cap = (f"⚪️ {when}ราชันชุดขาวลงสนาม! {vs_line(info)}\n"
               f"🏆 {info['comp']}\n⏰ {ko_th:%H:%M} น. (เวลาไทย)\n\nเชียร์สดไปด้วยกัน อัปเดตสกอร์ที่เพจนี้ตลอดเกม 🔥")
        out.append(("preview", "แมตช์เดย์!", lines, None, None, cap))

    # 11 ตัวจริง
    lu = madrid_lineup(summary)
    if lu and "lineup" not in done and (not started or now - info["kickoff"] < timedelta(minutes=10)):
        formation, xi = lu
        title = f"11 ตัวจริง ({formation})" if formation else "11 ตัวจริง"
        cap = (f"📋 11 ตัวจริง เรอัล มาดริด พบ {opp}" + (f" (แผน {formation})" if formation else "") + "\n\n"
               + "\n".join(f"• {p}" for p in xi))
        out.append(("lineup", title, xi, None, None, cap))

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
        people = [p["athlete"]["displayName"] for p in k.get("participants") or []]
        if typ == "kickoff" and (k.get("period") or {}).get("number", 1) == 1:
            if now - info["kickoff"] > timedelta(minutes=20):
                done.append(key)   # เริ่มไปนานแล้ว ไม่ต้องโพสต์
                continue
            cap = f"🔥 เริ่มแล้ว! {vs_line(info)}\n🏆 {info['comp']}\n\nHala Madrid! ⚪️"
            out.append((key, "เริ่มเกมแล้ว!", [info["comp"]], ("0", "0"), None, cap))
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
        elif typ == "red-card":
            who = f"{people[0]} ({tname(team)})" if people else tname(team)
            cap = f"🟥 ใบแดง! {who} นาที {minute}\n\n{score_line(info, cur)}"
            out.append((key, "ใบแดง!", [who, f"นาที {minute}"], cur, (255, 90, 90), cap))
        elif typ == "halftime":
            sc = halftime_score(events, k, info)
            cap = f"⏸ จบครึ่งแรก\n\n{score_line(info, sc)}\n\n{scorers_text(events)}".strip()
            out.append((key, "จบครึ่งแรก", scorer_lines(events) or [info["comp"]], sc, None, cap))

    # จบเกม
    if info["completed"] and "fulltime" not in done:
        mad, opp_sc = (cur[0], cur[1]) if info["madrid_home"] else (cur[1], cur[0])
        res = "ชนะ" if int(mad) > int(opp_sc) else "เสมอ" if mad == opp_sc else "แพ้"
        if "PEN" in info["status_name"] or "Pens" in info["detail"]:
            res = "จบเกม (ดวลจุดโทษ)"
        title = {"ชนะ": "จบเกม: มาดริดชนะ!", "เสมอ": "จบเกม: เสมอ", "แพ้": "จบเกม: มาดริดแพ้"}.get(res, res)
        emoji = {"ชนะ": "🏆", "เสมอ": "🤝", "แพ้": "💔"}.get(res, "⏱")
        cap = f"{emoji} {title}\n\n{score_line(info, cur)}\n🏆 {info['comp']}\n\n{scorers_text(events)}".strip()
        out.append(("fulltime", title, scorer_lines(events) or [info["comp"]], cur,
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


def scorer_lines(events):
    out = []
    for k in events:
        if k.get("scoringPlay"):
            people = [p["athlete"]["displayName"] for p in k.get("participants") or []]
            team = tname((k.get("team") or {}).get("displayName", ""))
            minute = (k.get("clock") or {}).get("displayValue", "")
            out.append(f"{people[0] if people else team} {minute} ({team})")
    return out[:10]


def scorers_text(events):
    lines = scorer_lines(events)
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
    from autopost import load_tokens, post_photo, OUTPUT_DIR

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

    posts = build_posts(summary, info, done, first_seen)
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

    for key, title, lines, score, hl, cap in posts:
        print(f"\n[{key}] {title} | {' / '.join(lines)}")
        card = make_live_card(info, title, lines, score, hl, page)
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

    if not test:
        save_state(state)


if __name__ == "__main__":
    main()
