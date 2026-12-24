"""ข้อมูลฟรีไม่ต้องใช้คีย์ สำหรับเพจข่าวไทย
- Air4Thai (กรมควบคุมมลพิษ): ค่า PM2.5 เฉลี่ย 24 ชม. รายสถานี ใช้เป็นตัวเลขประกอบข่าวฝุ่น
- Google Trends ไทย: ใช้เรียงลำดับข่าวที่ผ่านเกณฑ์แล้วเท่านั้น ไม่ใช่แหล่งข่าว
ถ้าเว็บล่มหรือข้อมูลเก่า ทุกฟังก์ชันคืนค่าว่าง ระบบโพสต์ทำงานต่อตามปกติ
"""
import html
import re
from datetime import datetime, timedelta, timezone

import requests

BKK = timezone(timedelta(hours=7))
AIR_URL = "https://air4thai.pcd.go.th/services/getNewAQI_JSON.php"
TREND_URL = "https://trends.google.com/trending/rss?geo=TH"
STANDARD = 37.5       # มาตรฐานไทย PM2.5 เฉลี่ย 24 ชม. (มคก./ลบ.ม.)
RED = 75.0            # เกินนี้ = สีแดง มีผลกระทบต่อสุขภาพ
MAX_AGE_H = 3
# ระบุคำที่หมายถึงมลพิษจริงเท่านั้น ไม่นับสำนวน "ปัดฝุ่น" "ฝุ่นตลบ"
DUST = re.compile(r"PM\s*2\.?5|(?:ค่า|วิกฤต|สู้|แก้|ปัญหา|จม)ฝุ่น|ฝุ่น(?:พิษ|จิ๋ว|ละออง|ควัน|พุ่ง|หนา|คลุ้ง|เกิน|สีแดง|สีส้ม)", re.I)
_memo = {}


def _get(url):
    r = requests.get(url, timeout=(6, 12), headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r


def _once(name, fn):
    if name not in _memo:
        try:
            _memo[name] = fn()
        except Exception as e:
            print(f"  ({name} ใช้ไม่ได้รอบนี้: {type(e).__name__})")
            _memo[name] = None
    return _memo[name]


def parse_air(data, now):
    """สถานีประจำที่ (ไม่นับรถเคลื่อนที่) ที่วัดไม่เกิน 3 ชม. เรียงจากฝุ่นมากไปน้อย"""
    rows = []
    for s in data.get("stations", []):
        last = s.get("AQILast") or {}
        try:
            when = datetime.strptime(f"{last['date']} {last['time']}", "%Y-%m-%d %H:%M").replace(tzinfo=BKK)
            value = float(last["PM25"]["value"])
        except (KeyError, TypeError, ValueError):
            continue
        age = (now - when).total_seconds() / 3600
        if s.get("stationType") == "MOBILE" or not 0 < value < 1000 or not -0.2 <= age <= MAX_AGE_H:
            continue
        rows.append({"area": " ".join(str(s.get("areaTH") or "").split()).strip(", "), "pm25": value,
                     "time": when, "bkk": s.get("stationType") == "BKK"})
    return sorted(rows, key=lambda r: -r["pm25"])


def air_rows(now=None):
    return _once("Air4Thai", lambda: parse_air(_get(AIR_URL).json(), now or datetime.now(BKK))) or []


def dust_facts(rows):
    if len(rows) < 30:        # ข้อมูลมาไม่ครบ ไม่เอาไปสรุปภาพรวม
        return ""
    over = [r for r in rows if r["pm25"] > STANDARD]
    red = [r for r in rows if r["pm25"] > RED]
    bkk = [r for r in rows if r["bkk"]]
    line = lambda r: f"{r['area']} {r['pm25']:.1f} (วัด {r['time']:%H:%M} น.)"
    out = [f"ค่าฝุ่น PM2.5 เฉลี่ย 24 ชั่วโมง หน่วย มคก./ลบ.ม. จาก Air4Thai กรมควบคุมมลพิษ วันที่ {max(r['time'] for r in rows):%d/%m/%Y}",
           f"เกินมาตรฐาน {STANDARD} จำนวน {len(over)} จาก {len(rows)} สถานีที่มีข้อมูลล่าสุด ระดับสีแดง (เกิน {RED:.0f}) {len(red)} สถานี",
           "สูงสุด: " + " | ".join(line(r) for r in rows[:5])]
    if bkk:
        out.append(f"กรุงเทพฯ สูงสุด: {line(bkk[0])} เกินมาตรฐาน {sum(r['pm25'] > STANDARD for r in bkk)} จาก {len(bkk)} สถานี")
    return "\n".join(out)


def dust_note(item):
    """ตัวเลขทางการสำหรับข่าวฝุ่นในไทย — ข่าวอื่นไม่แนบ"""
    if not DUST.search(item.get("title", "")):
        return ""
    return dust_facts(air_rows())


def dust_story(now=None):
    """วันที่ฝุ่นหนักจริง (เกินมาตรฐาน 10 สถานีขึ้นไป) สร้างข่าวค่าฝุ่นให้ระบบ X หาภาพ — ผู้เรียกคุมให้วันละครั้ง"""
    rows = air_rows(now)
    facts = dust_facts(rows)
    over = [r for r in rows if r["pm25"] > STANDARD]
    if not facts or len(over) < 10:
        return None
    top = rows[0]
    return {"id": f"air4thai-{top['time']:%Y-%m-%d}", "source": "Air4Thai กรมควบคุมมลพิษ", "link": "https://air4thai.pcd.go.th/",
            "title": f"ฝุ่น PM2.5 เกินมาตรฐาน {len(over)} สถานี สูงสุด {top['area']} {top['pm25']:.1f} มคก./ลบ.ม. (วัด {top['time']:%H:%M} น.)",
            "_score": 8, "_extra": [{"source": "Air4Thai", "title": x[:120]} for x in (
                [f"เกินมาตรฐาน {STANDARD} จำนวน {len(over)} จาก {len(rows)} สถานี (เฉลี่ย 24 ชม.)"]
                + [f"{r['area'][:80]} {r['pm25']:.1f} (วัด {r['time']:%H:%M} น.)" for r in rows[1:3]]
                + [f"กรุงเทพฯ สูงสุด {r['area'][:60]} {r['pm25']:.1f} (วัด {r['time']:%H:%M} น.)" for r in rows if r["bkk"]][:1])]}


def parse_trends(xml):
    out = []
    for block in re.findall(r"<item>(.*?)</item>", xml, re.S):
        term = html.unescape("".join(re.findall(r"<title>(.*?)</title>", block, re.S)[:1])).strip()
        news = [html.unescape(t).strip() for t in re.findall(r"<ht:news_item_title>(.*?)</ht:news_item_title>", block, re.S)]
        news = [t for t in news if re.search(r"[\u0E00-\u0E7F]", t)]     # เอาเฉพาะเรื่องที่มีข่าวไทย
        if term and news:
            out.append({"term": term, "news": news})
    return out


def trends():
    return _once("Google Trends", lambda: parse_trends(_get(TREND_URL).content.decode("utf-8", "replace"))) or []


def trending_term(title, topics, same_story):
    """เรื่องที่คนไทยกำลังค้น: พาดหัวตรงกับข่าวที่ Trends แนบมา หรือมีคำค้นครบทุกคำ (ต้องตั้งแต่ 2 คำ)"""
    low = title.lower()
    for t in topics:
        words = [w for w in t["term"].lower().split() if len(w) >= 3]
        if (len(words) >= 2 and all(w in low for w in words)) or same_story([title], t["news"]):
            return t["term"]
    return ""


def trending_first(items, topics, same_story):
    """ดันข่าวที่กำลังมาแรงขึ้น 1 คะแนนตอนเรียงลำดับ ไม่เปลี่ยนเกณฑ์ผ่าน"""
    boost = {}
    for i in items:
        term = trending_term(i.get("title", ""), topics, same_story)
        if term:
            boost[id(i)] = 1
            print(f"  กำลังมาแรง ({term}): {i['title'][:60]}")
    return sorted(items, key=lambda i: -(i.get("_score", 0) + boost.get(id(i), 0)))
