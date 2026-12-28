"""Tao news radar: current news agenda, not an invented social engagement score.

No extra AI calls. Multiple distinct sources and Google Trends are ranking
signals only; they do not prove virality, truth or duplicate event identity.
"""
import re
import time
from urllib.parse import urlsplit
import free_feeds

DESKS = {
    "accountability": r"ฮั้ว|สว\.|วุฒิสภา|ศาลฎีกา|ศาลรัฐธรรมนูญ|ป\.ป\.ช\.|ดีเอสไอ|ฟ้อง|สอบสวน|ทุจริต|งบประมาณ|ภาษี|สสส\.|ฝ่ายค้าน|ซักฟอก|แฉ|ชี้แจง|คดี|ฉายาสภา|ฉายารัฐบาล",
    "rights": r"ประกันสังคม|ผู้ประกันตน|บัตรทอง|สิทธิแรงงาน|ค่าจ้าง|ค่าแรง|เงินสมทบ|สวัสดิการ|บำนาญ|ค่าไฟ|ราคาน้ำมัน|ค่าครองชีพ|หนี้|ค่าโดยสาร",
    "public_risk": r"สารหนู|ตะกั่ว|กากอุตสาหกรรม|ขยะพิษ|สารพิษ|มลพิษ|ฝุ่น\s*PM|PM\s*2\.?5|น้ำประปา|เตือนภัย|น้ำท่วม|สแกมเมอร์|ข้อมูลรั่วไหล|อพยพ|โรงงานพิษ",
}
ROUTINE = re.compile(r"รดน้ำศพ|ร่วมอาลัย|พิธีสวด|แวะชิม|ชิมอาหาร|เดินถนนคนเดิน|อวยพร|เปิดงาน|ลงนาม\s*MOU|แถลงผลงาน|ของขวัญปีใหม่|ยอดเดินทาง|ราคาน้ำมันประจำวัน|อัปเดตราคาน้ำมัน")
MATERIAL = re.compile(r"รับฟ้อง|ไม่รับฟ้อง|ศาลสั่ง|ยื่นฟ้อง|ถูกกล่าวหา|เปิดหลักฐาน|เปิดเอกสาร|ตรวจสอบ|ผลตรวจ|คำสั่ง|สั่งหยุด|ประกาศใช้|ปรับขึ้น|ปรับลด|ลด\s*\d|หมดเขต|วันสุดท้าย|เตือนภัย|ปิดถนน|งบ\s*\d|ปฏิเสธ|โต้|ชี้แจง|ฉายา")
def _grams(s):
    s = re.sub(r"[^\w\u0e00-\u0e7f]", "", (s or "").lower())
    return {s[i:i+3] for i in range(max(0,len(s)-2))}
def _source(item):
    # Same RSS/Google copy from one newsroom counts once.
    source = re.sub(r"\s+", "", str(item.get("source","")).lower())
    aliases = {"มติชนออนไลน์":"มติชน","ข่าวสดออนไลน์":"ข่าวสด","thairath":"ไทยรัฐ","the standard":"thestandard"}
    return aliases.get(source, source) or (urlsplit(item.get("link","")).hostname or "")
def annotate(items, topics, same_story, now=None):
    now = time.time() if now is None else now
    scanned = [i for i in items if 0 <= now - i.get("ts",now) <= 6*3600][:240]
    rows = [(i,_grams(i.get("title")), _source(i)) for i in scanned]
    for i in items:
        title=i.get("title","")
        grams=_grams(title)
        source=_source(i)
        others=set()
        for peer, pg, ps in rows:
            if peer is i or not ps or ps==source or len(grams)<12 or len(pg)<12:
                continue
            n=len(grams & pg)
            # Conservative similarity; only for prioritization, never dedup.
            if n>=10 and n/min(len(grams),len(pg))>=.42 and n/max(len(grams),len(pg))>=.23:
                others.add(ps)
        desk=next((k for k,p in DESKS.items() if re.search(p,title,re.I)), "")
        routine=bool(ROUTINE.search(title) and not MATERIAL.search(title))
        trend=free_feeds.trending_term(title,topics,same_story) if topics else ""
        age=max(0,(now-i.get("ts",now))/3600)
        freshness=1.15 if age<=1.5 else .55 if age<=3 else 0
        score=freshness+(1.25 if desk else 0)+(min(len(others),3)*.45)+(1.6 if trend else 0)-(3 if routine else 0)
        i["_tao_radar"]={"desk":desk,"freshness":round(age,2),"related_outlets":len(others),"trend":trend,"routine":routine,"priority":score}
    return items
def candidate_key(i):
    return (-i.get("_tao_radar",{}).get("priority",0),-i.get("ts",0))
def publish_key(score,i):
    # AI gate still decides eligibility; priority only orders stories that pass.
    return -(score + min(2.5, max(-2.5, i.get("_tao_radar",{}).get("priority",0)*.65)))
def round_quota(current, left_today, left_page, max_posts):
    """Daily target is a cap, not a quota to force-fill."""
    return max(0,min(current,left_today,left_page,max_posts))
