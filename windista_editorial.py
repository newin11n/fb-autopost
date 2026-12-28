"""Windista editorial cards: original photo always contained, never cropped.
Shared by the GitHub pipeline and the local manual renderer. Chromium shapes Thai
with bundled fonts. All news and analysis cards use a fixed 4:5 mobile layout
and a true translucent frosted-glass headline. Original photos are contained.
"""
import html, io, math, os, re, shutil, subprocess, tempfile
from pathlib import Path
from PIL import Image

BASE = Path(__file__).resolve().parent
LOGO = BASE / "logos" / "498481313357999.png"
W, H = 1080, 1350
COLORS = {"focus": "#FF5959", "gold": "#FFD940"}

def photo_geometry(width, height, face=None):
    """Fixed 4:5 artwork; retain every original pixel without stretch or crop."""
    if width <= 0 or height <= 0:
        raise ValueError("invalid photo")
    scale = min(W/width, 1120/height)
    pw, ph = width*scale, height*scale
    return "wide", ((W-pw)/2, max(0,(965-ph)/2), pw, ph)

def canvas_size(width,height,face=None):
    photo_geometry(width,height,face)
    return W,H

def validate_subject_season(subjects, story_season, historical=False):
    """Fail closed before composing a contemporary analysis in the wrong kit."""
    from datetime import datetime, timezone, timedelta
    dt=datetime.now(timezone(timedelta(hours=7)))
    year=dt.year if dt.month>=7 else dt.year-1
    current=f"{year}/{str(year+1)[-2:]}"
    if not story_season or not re.fullmatch(r"\d{4}/\d{2}",str(story_season)):
        raise ValueError("Specify the exact story season (YYYY/YY) before rendering")
    if not historical and story_season!=current:
        raise ValueError(f"Contemporary analysis requires current season {current}, not {story_season}")
    for subject in subjects:
        if subject.get("season")!=story_season or not subject.get("season_qa"):
            raise ValueError("Each actual player photograph must match the story season and pass kit/date QA")

def analysis_scene(subjects):
    """Compose verified real transparent player assets into one editorial scene.

    Each item has path/name/source; alpha assets must already have passed
    visual cutout QA. The scene is a graphic, not a claim of a shared event.
    No content-aware cropping, no real-photo regeneration, no split panels.
    """
    from PIL import ImageDraw, ImageFilter
    if not 2 <= len(subjects) <= 5:
        raise ValueError("Analysis requires 2–5 relevant people with verified transparent photos")
    if len({s.get("name","").casefold().strip() for s in subjects})!=len(subjects):
        raise ValueError("Repeated analysis subject")
    ims=[]
    for s in subjects:
        if not s.get("name") or not s.get("source") or not s.get("cutout_qa"):
            raise ValueError("Every subject needs identity, source and passed cutout QA")
        with Image.open(s["path"]) as source:
            if "A" not in source.getbands(): raise ValueError("Subject must be transparent")
            im=source.convert("RGBA")
        alpha=im.getchannel("A")
        if alpha.getextrema()[0]>8 or alpha.getextrema()[1]<220:
            raise ValueError("Opaque or invalid subject cutout")
        bbox=alpha.getbbox()
        if not bbox: raise ValueError("Empty subject cutout")
        ims.append(im.crop(bbox)) # remove empty transparent padding only; preserve all opaque pixels
    # Mobile portrait: asymmetric layered composition instead of a small
    # horizontal row. Preserve each cutout's full alpha bounds.
    w,h,n=1080,1120,len(ims)
    bg=Image.new("RGB",(w,h))
    px=bg.load()
    for y in range(h):
        for x in range(w):
            left=max(0,1-((x-200)**2/800**2+(y-320)**2/1050**2)**.5)
            right=max(0,1-((x-920)**2/740**2+(y-380)**2/1050**2)**.5)
            px[x,y]=(int(8+10*left+58*right),int(13+30*left+4*right),int(27+64*left+17*right))
    d=ImageDraw.Draw(bg)
    for k in range(4):
        d.arc((-420,80+k*100,1500,890+k*100),15,165,fill=(36,43,66),width=3)
    scene=bg.convert("RGBA")
    main=n//2
    def place(i, cx, top, maxw,maxh):
        im=ims[i]
        scale=min(maxw/im.width,maxh/im.height)
        im=im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))),Image.LANCZOS)
        x=max(0,min(w-im.width,round(cx-im.width/2)))
        y=max(0,min(h-im.height,round(top)))
        shadow=Image.new("RGBA",im.size,(0,0,0,0));shadow.putalpha(im.getchannel("A").point(lambda a:a//3))
        scene.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)),(x,y))
        scene.alpha_composite(im,(x,y))
    others=[i for i in range(n) if i!=main]
    if n>=4:
        # A wide, expressive secondary pose makes a natural hero layer.
        hero=max(others,key=lambda i:ims[i].width/ims[i].height)
        place(hero,540,64,1020,690)
        others.remove(hero)
        centers=[180,900] if len(others)==2 else [135,355,930]
        for i,cx in zip(others,centers):
            place(i,cx,510 if cx<500 else 560,300 if len(others)==3 else 360,600)
        place(main,590,345,450,760)
    elif n==3:
        for i,cx in zip(others,[190,890]):
            place(i,cx,265,370,820)
        place(main,540,110,470,990)
    else:
        place(others[0],270,175,520,930)
        place(main,788,108,550,1000)
    return scene.convert("RGB")

def _rich(text, highlights=()):
    """Thai headlines wrap only at explicit word/phrase boundaries.

    Each whitespace-delimited phrase is an indivisible inline block. Known
    multiword names and titles are grouped before wrapping, including when
    the highlight boundary falls inside a phrase. Never let Chromium's Thai
    dictionary split a proper name or a compound (e.g. มูรินโญ่, พรีเมียร์ลีก).
    """
    import yaml
    text = str(text or "").strip()
    spans = [m.group(1) for m in re.finditer(r"\[([^\]]+)\]", text)]
    text = re.sub(r"\[([^\]]+)\]", r"\1", text)
    if isinstance(highlights, str):
        highlights = [highlights]
    words = {str(x).strip() for x in list(highlights or []) + spans if str(x).strip()}
    names = yaml.safe_load((BASE / "thai_names.yaml").read_text(encoding="utf-8")).get("names", {})
    protected = {v for v in names.values() if isinstance(v, str)}
    protected.update(words)
    protected.update(("ราชันชุดขาว", "พรีเมียร์ลีก", "มูรินโญ่", "กามาวิงก้า",
                      "ลาลีกา", "ยูฟ่า แชมเปียนส์ลีก", "อันดับ", "The Guardian"))
    # If a supplied explicit line break is inside a known name, repair it.
    for name in sorted(protected, key=len, reverse=True):
        for i in range(1, len(name)):
            if "|" in text:
                text = text.replace(name[:i]+"|"+name[i:], name)
                if name[i:i+1] == " ":
                    text = text.replace(name[:i]+"|"+name[i+1:], name)
    pattern = re.compile("(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + ")") if words else None
    phrases = sorted((p for p in protected if " " in p), key=len, reverse=True)
    phrase_pattern = re.compile("|".join(re.escape(p) for p in phrases) + r"|[^\s]+")
    glue = {"และ", "กับ", "ของ", "ที่", "จะ", "ไม่", "ให้", "เพื่อ", "ยัง", "ต้อง", "แต่", "ใน", "จาก", "โดย"}
    def line_markup(line):
        units = phrase_pattern.findall(line.strip())
        merged = []
        pending = ""
        for unit in units:
            pending = (pending + " " + unit).strip()
            if unit not in glue:
                merged.append(pending)
                pending = ""
        if pending:
            if merged:
                merged[-1] += " " + pending
            else:
                merged.append(pending)
        def marked(unit):
            body = "".join("<em>" + html.escape(x) + "</em>" if x in words else html.escape(x)
                           for x in (pattern.split(unit) if pattern else [unit]))
            return '<span class="nowrap">' + body + '</span>'
        return " ".join(marked(unit) for unit in merged)
    return "<br>".join(line_markup(line) for line in text.split("|"))


def editorial_html(photo_path, width, height, headline, label="", highlight=None, speaker="", quote=False, logo_path=LOGO, face=None):
    _, (x,y,pw,ph)=photo_geometry(width,height,face)
    photo_uri=Path(photo_path).resolve().as_uri()
    logo_uri=Path(logo_path).resolve().as_uri()
    font_uri=(BASE/"fonts"/"Kanit-Bold.ttf").as_uri()
    med_uri=(BASE/"fonts"/"NotoSansThai-Medium.ttf").as_uri()
    head=_rich(headline,highlight)
    who=html.escape(str(speaker or "").strip())
    is_quote=bool(quote or who or str(label).upper()=="QUOTE")
    label=html.escape(str(label or ("QUOTE" if is_quote else "REPORT")).strip().upper())
    quote_mark='<div class="quote">“</div>' if is_quote else ''
    attr=f'<div class="speaker">{who}</div>' if who else ""
    return f"""<!doctype html><html lang="th"><meta charset="utf-8"><style>
@font-face{{font-family:Kanit;src:url('{font_uri}')}}@font-face{{font-family:ThaiMed;src:url('{med_uri}')}}
*{{box-sizing:border-box}} html,body{{margin:0;width:1080px;height:1350px;overflow:hidden}}body{{font-family:Kanit,sans-serif;color:#fff;background:#10182b}}
.canvas{{position:relative;width:1080px;height:1350px;overflow:hidden;background:#10182b}}
.extension{{position:absolute;inset:0;background-image:url('{photo_uri}');background-size:cover;background-position:center;filter:blur(42px) brightness(.58);transform:scale(1.12)}}
.photo{{position:absolute;left:{x:.3f}px;top:{y:.3f}px;width:{pw:.3f}px;height:{ph:.3f}px;object-fit:contain;display:block;filter:none}}
.veil{{position:absolute;inset:0;pointer-events:none;background:linear-gradient(180deg,transparent 54%,rgba(10,19,35,.12) 67%,rgba(12,18,32,.52) 100%);}}
.logo{{position:absolute;left:38px;top:30px;width:180px;height:80px;object-fit:contain;z-index:4;filter:drop-shadow(0 4px 8px #0008)}}
.panel{{position:absolute;left:44px;right:44px;top:968px;bottom:52px;border-radius:12px;overflow:hidden;
  background:linear-gradient(116deg,rgba(46,72,110,.54),rgba(18,30,50,.72) 49%,rgba(89,30,53,.39));backdrop-filter:blur(27px) saturate(1.35);-webkit-backdrop-filter:blur(27px) saturate(1.35);
  border:2px solid rgba(235,241,255,.55);box-shadow:0 8px 25px #0a102b40,inset 0 1px 2px #fff3;display:flex;align-items:center;justify-content:center;z-index:2;text-align:center}}
.panel:after{{content:"";position:absolute;right:0;top:0;width:100px;height:87px;border-top:2px solid #e6c35a;border-right:2px solid #e6c35a;border-radius:0 10px 0 0;pointer-events:none}}
.copy{{width:100%;padding:12px 25px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px}}
.tag{{font-family:Kanit;color:#fff;font-size:25px;letter-spacing:3.4px;display:flex;align-items:center;gap:13px;text-shadow:0 3px 8px #0008}}
.tag:before,.tag:after{{content:"";width:52px;height:3px;background:linear-gradient(90deg,transparent,#eacb75)}}
.tag:after{{transform:rotate(180deg)}} .quote{{font-size:42px;line-height:.65;color:#FFD940}}
h1{{font-family:Kanit;margin:0;width:100%;line-height:1.16;font-size:{64 if is_quote else 81}px;letter-spacing:-.35px;font-weight:700;text-shadow:0 3px 12px #0008;overflow-wrap:normal;word-break:normal;text-wrap:balance}}
.nowrap{{display:inline-block;white-space:nowrap;overflow-wrap:normal;word-break:keep-all}} h1 em{{color:#ffe048;font-style:normal;text-shadow:0 2px 8px #0005}}
.speaker{{font-family:ThaiMed;font-size:27px;color:#fff}}
</style><div class="canvas"><div class="extension"></div><img class="photo" src="{photo_uri}"><div class="veil"></div><img class="logo" src="{logo_uri}"><div class="panel"><div class="copy"><div class="tag">WINDISTA {label}</div>{quote_mark}<h1 id="head">{head}</h1>{attr}</div></div></div>
<script>
document.fonts.ready.then(()=>{{
 const panel=document.querySelector('.panel'),copy=document.querySelector('.copy'),h=document.querySelector('h1');
 const units=[...h.querySelectorAll('.nowrap')];
 const bad=()=>copy.scrollHeight>panel.clientHeight-6||h.scrollWidth>h.clientWidth+1||units.some(u=>u.getBoundingClientRect().width>h.clientWidth+1);
 let fs=parseFloat(getComputedStyle(h).fontSize);
 while(bad()&&fs>36){{fs--;h.style.fontSize=fs+'px';}}
 if(bad()){{document.documentElement.dataset.fit='fail';document.body.style.border='8px solid #f00';}}
 else {{document.documentElement.dataset.fit='ok';document.documentElement.dataset.lines=JSON.stringify(units.map(u=>[u.textContent,Math.round(u.getBoundingClientRect().top)]));}}
}});
</script></html>"""

def chrome_path():
    for v in (os.environ.get("CHROME_BIN"), shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
        if v and os.path.isfile(v):
            return v
    raise RuntimeError("Chromium not available; no fallback that crops the photo")

def render(photo, headline, label="", highlight=None, speaker="", quote=False, face=None):
    """Render exact CSS layout in isolated Chromium. No GUI / existing profile."""
    with tempfile.TemporaryDirectory(prefix="windista-editorial-") as tmp:
        p=Path(tmp)
        src=p/"source.png"
        photo.save(src)
        page=p/"card.html"; page.write_text(editorial_html(src, *photo.size, headline, label, highlight, speaker, quote, face=face),encoding="utf-8")
        shot=p/"card.png"
        cw,ch=canvas_size(*photo.size,face)
        base=[chrome_path(),"--headless=new","--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--hide-scrollbars","--no-first-run","--allow-file-access-from-files",f"--user-data-dir={p/'profile'}","--virtual-time-budget=3500",f"--window-size={cw},{ch}","--force-device-scale-factor=1"]
        verify=subprocess.run(base+["--dump-dom",page.as_uri()],capture_output=True,text=True,timeout=45)
        if verify.returncode or 'data-fit="ok"' not in verify.stdout:
            raise RuntimeError("Windista text fit check failed; shorten the headline or try another photo")
        result=subprocess.run(base+["--force-device-scale-factor=2",f"--screenshot={shot}",page.as_uri()],capture_output=True,timeout=45)
        if result.returncode or not shot.is_file():
            raise RuntimeError("Windista card screenshot failed")
        im=Image.open(shot).convert("RGB")
        im=im.resize((W,H),Image.LANCZOS)
        buf=io.BytesIO();im.save(buf,"JPEG",quality=95,subsampling=0,optimize=True);return buf.getvalue()
