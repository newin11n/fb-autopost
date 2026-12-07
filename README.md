# ระบบโพสต์ข่าวลงเพจ Facebook อัตโนมัติ (ฟรี)

ดึงข่าวจาก RSS → ให้ AI เรียบเรียงใหม่ → ทำการ์ดพาดหัว → โพสต์ลงเพจ
รันบน GitHub Actions ทุกชั่วโมง (06:00–23:00 น.) **ปิดคอมได้**
แต่ละเพจมีแหล่งข่าว โควตาต่อวัน และสไตล์การเขียนของตัวเอง (ตั้งใน `config.yaml` หัวข้อ `pages`)
โลโก้เพจ: วางไฟล์ `logos/<ไอดีเพจ>.png`

```
config.yaml        ← ตั้งค่าทั้งหมด (แหล่งข่าว, คีย์เวิร์ด, สไตล์, สีการ์ด)
autopost.py        ← ตัวโปรแกรม
posted.json        ← รายการข่าวที่โพสต์แล้ว (กันโพสต์ซ้ำ อัปเดตอัตโนมัติ)
.github/workflows/autopost.yml ← ตั้งเวลารัน
fonts/             ← ฟอนต์ Kanit (OFL ใช้ฟรี)
```

---

## ขั้นที่ 1: ขอ Page ID และ Page Token (ทำครั้งเดียว)

1. เข้า <https://developers.facebook.com> → **My Apps** → **Create App**
   - เลือกแบบที่มีการจัดการเพจ (Use case: *Manage everything on your Page* / ประเภท Business)
2. เปิด **Graph API Explorer**: <https://developers.facebook.com/tools/explorer>
   - เลือกแอปที่เพิ่งสร้าง
   - กด **Add a Permission** แล้วเลือก `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`
   - กด **Generate Access Token** → ล็อกอินและเลือกเพจที่จะให้โพสต์
3. ทำให้ token ไม่หมดอายุ:
   - ก๊อป token ไปวางที่ <https://developers.facebook.com/tools/debug/accesstoken> → กด **Extend Access Token** → ก๊อป token ใหม่ (อายุยาว)
   - กลับไป Graph API Explorer วาง token ใหม่ในช่อง Access Token แล้วเรียก `me/accounts`
   - ในผลลัพธ์จะเห็นเพจของคุณ:
     - `id` → คือ **FB_PAGE_ID**
     - `access_token` → คือ **FB_PAGE_TOKEN** (แบบนี้จะไม่หมดอายุ)
   - เช็กได้ที่ Access Token Debugger ว่า Expires = **Never**

> ⚠️ ห้ามแชร์ token นี้ให้ใคร และห้ามใส่ลงในไฟล์โค้ด ใส่ใน GitHub Secrets เท่านั้น

## ขั้นที่ 2: ขอคีย์ AI (ฟรี)

- **Gemini (แนะนำ ฟรี)**: <https://aistudio.google.com/apikey> → Create API key → ได้ **GEMINI_API_KEY**
- หรือ **Claude**: <https://console.anthropic.com> → ได้ **ANTHROPIC_API_KEY** แล้วแก้ `ai_provider: anthropic` ใน config.yaml

## ขั้นที่ 3: ขึ้น GitHub

1. สร้าง repo ใหม่ที่ <https://github.com/new> → เลือก **Private**
2. อัปโหลดไฟล์ทั้งหมดในโฟลเดอร์นี้ (รวมโฟลเดอร์ `.github` ด้วย)
3. ไปที่ repo → **Settings → Secrets and variables → Actions → New repository secret** เพิ่ม:
   | Name | Value |
   |---|---|
   | `FB_PAGE_ID` | ไอดีเพจ |
   | `FB_PAGE_TOKEN` | Page token จากขั้นที่ 1 |
   | `GEMINI_API_KEY` | คีย์ Gemini |
   | `FB_PAGE_ID_2` | ไอดีเพจที่ 2 (ถ้ามี) |
   | `FB_PAGE_TOKEN_2` | Page token ของเพจที่ 2 (ถ้ามี) |
4. ไปที่ **Settings → Actions → General → Workflow permissions** เลือก **Read and write permissions** → Save

## ขั้นที่ 4: ทดสอบ

แท็บ **Actions** → **Facebook News AutoPost** → **Run workflow**
ดู log ได้ว่าโพสต์ข่าวอะไรไป หลังจากนั้นระบบจะรันเองตามเวลา

---

## ปรับแต่ง (แก้ใน config.yaml)

| อยากได้ | แก้ตรงไหน |
|---|---|
| เปลี่ยน/เพิ่มเว็บข่าว | `feeds` |
| เอาเฉพาะข่าวบางหมวด | `include_keywords: ["ฟุตบอล", "บอลไทย"]` |
| ไม่เอาข่าวบางประเภท | `exclude_keywords` |
| โพสต์มาก/น้อยลง | `max_posts_per_run` และเวลาใน `.github/workflows/autopost.yml` (`cron`) |
| โพสต์เป็นลิงก์แทนการ์ด | `post_mode: link` |
| สีการ์ด / ชื่อเพจ | `card`, `page_name` |
| น้ำเสียงการเขียน | `writing_style` |

## ทดสอบบนเครื่องตัวเอง (ไม่โพสต์จริง)

```bash
pip install -r requirements.txt
DRY_RUN=1 GEMINI_API_KEY=ใส่คีย์ python autopost.py
```

ผลลัพธ์ (ข้อความ + ภาพการ์ด) จะอยู่ในโฟลเดอร์ `output/`

## ข้อควรรู้

- AI ถูกสั่งให้ **เรียบเรียงใหม่ด้วยภาษาของเพจ** และทุกโพสต์ **ใส่เครดิตและลิงก์ที่มา** ระบบไม่ได้ก๊อปภาพหรือเนื้อข่าวต้นฉบับไปโพสต์ เพื่อลดความเสี่ยงเรื่องลิขสิทธิ์และการโดน Facebook ลดการมองเห็น
- อย่าตั้งให้โพสต์ถี่เกินไป (แนะนำไม่เกิน 10–15 โพสต์ต่อวัน) Facebook อาจมองว่าเป็นสแปม
- GitHub Actions อาจรันช้ากว่าเวลาที่ตั้งไว้ 5–15 นาที เป็นเรื่องปกติ
- ถ้าโพสต์ไม่ขึ้น ให้ดู log ในแท็บ Actions เพราะข้อความ error จาก Facebook จะบอกสาเหตุ (ส่วนใหญ่คือ token หมดอายุหรือสิทธิ์ไม่ครบ)
