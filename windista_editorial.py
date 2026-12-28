"""Windista editorial cards: original photo always contained, never cropped.
Shared by the GitHub pipeline and the local manual renderer. Chromium shapes Thai
with bundled fonts. All original photos use one full-width scene and a
bottom gradient. Analysis composes transparent real subjects in one scene.
"""
import html, io, math, os, re, shutil, subprocess, tempfile
from pathlib import Path
from PIL import Image

BASE = Path(__file__).resolve().parent
LOGO = BASE / "logos" / "498481313357999.png"
W, H = 1080, 2240
COLORS = {"focus": "#FF5959", "gold": "#FFD940"}

def photo_geometry(width, height, face=None):
    """Single-scene full original, proportional, centered, no lateral text panel.

    The canvas grows with the original aspect ratio. Very tall originals are
    contained with a soft edge extension instead of cropping the photograph.
    """
    if width <= 0 or height <= 0:
        raise ValueError("invalid photo")
    scale = min(W/width, (H-180)/height)
    pw,ph = width*scale,height*scale
    return "wide",((W-pw)/2,0,pw,ph)

def canvas_size(width,height,face=None):
    _,(_,_,_,ph)=photo_geometry(width,height,face)
    return W,min(H,max(740,round(ph)+180))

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
    w=1080; n=len(ims)
    # Main subject goes in the middle (index n//2), with a wider share.
    weights=[1.0]*n; weights[n//2]=1.40
    slots=[]; x=0
    for wt in weights:
        sw=w*wt/sum(weights); slots.append((x,sw)); x+=sw
    scaled=[]
    for im,(_,sw) in zip(ims,slots):
        scale=min(sw*1.12/im.width,850/im.height)
        scaled.append(im.resize((round(im.width*scale),round(im.height*scale)),Image.LANCZOS))
    h=max(610,max(im.height for im in scaled)+100)
    bg=Image.new("RGB",(w,h))
    px=bg.load()
    for y in range(h):
        for x in range(w):
            glow=max(0,1-((x-w/2)**2/650**2+(y-h*.35)**2/(h*.9)**2)**.5)
            px[x,y]=(int(9+35*glow),int(12+46*glow),int(22+71*glow))
    scene=bg.convert("RGBA")
    # Back-to-front, main subject last, with side subjects symmetrically aligned.
    order=sorted(range(n),key=lambda i: -abs(i-n//2))
    for i in order:
        im=scaled[i]; x0,sw=slots[i]
        x=round(x0+sw/2-im.width/2); y=h-im.height-25
        x=max(0,min(w-im.width,x))
        shadow=Image.new("RGBA",im.size,(0,0,0,100)); shadow.putalpha(im.getchannel("A").point(lambda a:a//3))
        scene.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)),(x,y))
        scene.alpha_composite(im,(x,y))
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
    mode, box = photo_geometry(width, height, face)
    x,y,pw,ph=box
    _, canvas_h=canvas_size(width,height,face)
    photo_uri=Path(photo_path).resolve().as_uri()
    logo_uri=Path(logo_path).resolve().as_uri()
    font_uri=(BASE/"fonts"/"NotoSansThai-SemiBold.ttf").as_uri()
    med_uri=(BASE/"fonts"/"NotoSansThai-Medium.ttf").as_uri()
    quote_font=(BASE/"fonts"/"Kanit-Bold.ttf").as_uri()
    head = _rich(headline, highlight)
    who = html.escape(str(speaker or "").strip())
    is_quote = bool(quote or who or str(label).upper()=="QUOTE")
    label = str(label or "").strip().upper()
    if mode=="side":
        panel=(42,134,405,canvas_h-178); logo=(42,35,164,73); text_size=48 if not is_quote else 46
    elif mode=="overlay_side":
        panel=(30,98,410,canvas_h-110); logo=(30,22,136,58); text_size=38 if not is_quote else 35
    else:
        top=max(300,round(y+ph-145)); panel=(44,top,992,canvas_h-top-16); logo=(38,25,164,73)
        text_size=62 if not is_quote else 52
    # The original photo touches the edge. Soft gradients are composited on
    # the photograph, rather than surrounding it with a rectangular frame.
    if mode!="wide":
        seam=max(0,x)
        fade_end=min(460,max(seam+45,447))
        veil=f"linear-gradient(90deg,#0e1320 0px,#0e1320 {max(0,seam-2):.1f}px,#0e1320e6 {max(seam,375):.1f}px,#0e132055 {fade_end-17:.1f}px,transparent {fade_end:.1f}px)"
        if ph<canvas_h-1:
            veil=f"linear-gradient(180deg,transparent {max(0,ph-96):.1f}px,#0e1320 {ph:.1f}px),"+veil
    else:
        veil=f"linear-gradient(180deg,transparent {max(0,ph-150):.1f}px,#0e1320cc {max(0,ph-65):.1f}px,#0e1320 {ph:.1f}px)"
    px,py,panel_w,panel_h=panel; lx,ly,lw,lh=logo
    # Direct quote uses decorative quotation marks only when a speaker or QUOTE
    # metadata is present, never fabricates speech for a factual headline.
    mark='<div class="quote">“</div>' if is_quote else (f'<div class="tag">{html.escape(label or "REPORT")}</div>')
    attr=f'<div class="speaker"><span></span>{who}</div>' if who else ""
    tail='<div class="echo">”</div>' if is_quote and mode!="wide" else ""
    return f"""<!doctype html><html lang="th"><meta charset="utf-8"><style>
@font-face{{font-family:Thai;src:url('{font_uri}')}}@font-face{{font-family:ThaiMed;src:url('{med_uri}')}}@font-face{{font-family:Kanit;src:url('{quote_font}')}}
*{{box-sizing:border-box}} html,body{{margin:0;width:1080px;height:{canvas_h}px;overflow:hidden}}body{{background:#0a0d17;font-family:Thai, sans-serif;color:#fff}}
.canvas{{position:relative;width:1080px;height:{canvas_h}px;overflow:hidden;background:radial-gradient(ellipse at 10% 100%,#481c28 0%,transparent 42%),#0e1320}}
.mesh{{position:absolute;inset:0;background:#0e1320}}
.extension{{position:absolute;inset:0;background-image:url('{photo_uri}');background-size:cover;background-position:center top;filter:blur(34px) brightness(.48);transform:scale(1.06);opacity:{1 if pw<W-.5 else 0}}}
.photo{{position:absolute;left:{x:.3f}px;top:{y:.3f}px;width:{pw:.3f}px;height:{ph:.3f}px;object-fit:contain;object-position:center;display:block;filter:none}}
.veil{{position:absolute;inset:0;pointer-events:none;background:{veil}}}
.logo{{position:absolute;left:{lx}px;top:{ly}px;width:{lw}px;height:{lh}px;object-fit:contain;z-index:4;filter:drop-shadow(0px 4px 10px #000a)}}
.ornament{{position:absolute;left:{30 if mode!='wide' else 30}px;top:{160 if mode!='wide' else py+15}px;width:3px;height:{max(20,panel_h-30)}px;background:linear-gradient(180deg,#ff5959,transparent 42%,#ffd940 88%,transparent);opacity:.85}}
.panel{{position:absolute;left:{px}px;top:{py}px;width:{panel_w}px;height:{panel_h}px;display:flex;align-items:center;justify-content:center;text-align:center;overflow:hidden;z-index:2}}
.copy{{width:100%;padding:{'0 4px 0 13px' if mode!='wide' else '0 15px'};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:{24 if mode=="side" else 9}px;position:relative}}
.quote{{font-family:Kanit;font-size:{72 if mode=="overlay_side" else (132 if mode=="side" else 52)}px;line-height:.68;color:#FFD940;height:{45 if mode=="overlay_side" else (82 if mode=="side" else 32)}px;align-self:center;text-shadow:0 6px 14px #0006}}
.tag{{color:#FFD940;font-family:Kanit;font-size:{23 if mode=="overlay_side" else (32 if mode=="side" else 29)}px;letter-spacing:3px;border-bottom:4px solid #FF5959;padding:0 0 7px}}
h1{{width:100%;margin:0;line-height:1.34;font-size:{text_size}px;letter-spacing:-.45px;font-weight:600;overflow-wrap:normal;word-break:normal;text-wrap:balance;text-shadow:0 4px 14px #0008}}
.nowrap{{display:inline-block;white-space:nowrap;overflow-wrap:normal;word-break:keep-all}} h1 em{{color:#FFD940;font-style:normal;text-shadow:0 2px 9px #000a}} .speaker{{font-family:ThaiMed;font-size:{28 if mode=="overlay_side" else (40 if mode=="side" else 29)}px;line-height:1.3;display:flex;align-items:center;gap:13px;color:#fff;max-width:100%;white-space:normal}}
.speaker span{{height:37px;width:4px;min-width:4px;background:#FFD940;display:inline-block}}
.echo{{position:absolute;font-family:Kanit;font-size:286px;line-height:1;left:260px;bottom:6px;color:#ff595926;pointer-events:none}}
</style><div class="canvas"><div class="mesh"></div><div class="extension"></div><img class="photo" src="{photo_uri}"><div class="veil"></div><div class="ornament"></div><img class="logo" src="{logo_uri}"><div class="panel"><div class="copy">{mark}<h1 id="head">{head}</h1>{attr}</div></div>{tail}</div>
<script>
document.fonts.ready.then(()=>{{
 const panel=document.querySelector('.panel'), copy=document.querySelector('.copy'), h=document.querySelector('h1');
 const units=[...h.querySelectorAll('.nowrap')];
 const bad=()=> copy.scrollHeight>panel.clientHeight-4 || h.scrollWidth>h.clientWidth+1 || units.some(u=>u.getBoundingClientRect().width>h.clientWidth+1);
 let fs=parseFloat(getComputedStyle(h).fontSize);
 while(bad()&&fs>36){{fs--;h.style.fontSize=fs+'px';}}
 if(bad()){{document.documentElement.dataset.fit='fail';document.body.style.border='8px solid #f00';}}
 else {{
  document.documentElement.dataset.fit='ok';
  document.documentElement.dataset.lines=JSON.stringify(units.map(u=>[u.textContent,Math.round(u.getBoundingClientRect().top)]));
 }}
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
        im=im.resize((2048,round(ch*2048/cw)),Image.LANCZOS)
        buf=io.BytesIO();im.save(buf,"JPEG",quality=95,subsampling=0,optimize=True);return buf.getvalue()
