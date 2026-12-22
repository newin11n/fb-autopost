import json,hashlib,os,time,re,atexit
from collections import Counter
from datetime import datetime,timedelta,timezone
from pathlib import Path

# Short-lived, exact-input results only; never cache a final editorial approval.
PATH = Path(__file__).with_name("ai_cache.json")
MAX_ENTRIES = 2500
try:
    _data = json.loads(PATH.read_text(encoding="utf-8"))
    if not isinstance(_data,dict): _data = {}
except (OSError,ValueError):
    _data = {}
_cooldowns = {}
_requests = Counter()

def record(model,status):
    _requests[(model,status)] += 1

def report():
    if _requests:
        print('Gemini actual HTTP requests:', ', '.join(f'{m} {st}={n}' for (m,st),n in sorted(_requests.items())))

atexit.register(report)

def key(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False,sort_keys=True,default=str).encode("utf-8")).hexdigest()

def get(k):
    entry = _data.get(k)
    if isinstance(entry,dict) and entry.get("until",0) > time.time():
        return entry.get("value")
    return None

def put(k,value,ttl=7200):
    _data[k]={"until":time.time()+ttl,"value":value}
    flush()

def flush():
    global _data
    now=time.time()
    _data={k:v for k,v in _data.items() if isinstance(v,dict) and v.get("until",0)>now}
    _data=dict(sorted(_data.items(),key=lambda kv:kv[1]["until"])[-MAX_ENTRIES:])
    tmp=PATH.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(_data,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        os.replace(tmp,PATH)
    except OSError as exc:
        print("AI cache save failed:",type(exc).__name__)

def daily_reset(now=None):
    from zoneinfo import ZoneInfo
    p=ZoneInfo("America/Los_Angeles")
    now=datetime.now(p) if now is None else now.astimezone(p)
    return (now.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)).timestamp()

def block_model(model,response):
    status=response.status_code
    if status not in (429,503): return
    try:
        err=response.json().get("error",{})
        details=err.get("details",[])
    except (ValueError,AttributeError):
        details=[]
    delay=90 if status==429 else 30
    try:
        delay=max(delay,float(response.headers.get("Retry-After",0)))
    except (ValueError,TypeError): pass
    daily=False
    for detail in details if isinstance(details,list) else []:
        if not isinstance(detail,dict): continue
        for v in detail.get("violations",[]):
            if not isinstance(v,dict): continue
            q=(str(v.get("quotaId",""))+" "+str(v.get("quotaMetric",""))).lower()
            if q:
                print("Gemini quota dimension:", re.sub(r"[^a-z0-9_ /.-]", "", q)[:160])
            if "perday" in q or "per_day" in q or "daily" in q: daily=True
        m=re.fullmatch(r"([0-9.]+)s",str(detail.get("retryDelay","")))
        if m: delay=max(delay,float(m.group(1)))
    until=daily_reset() if status==429 and daily else time.time()+min(delay,1800)
    _cooldowns[model]=(until,status)
    if daily and status==429:
        put(key("daily-limit",model,hashlib.sha256(os.environ.get("GEMINI_API_KEY","").encode()).hexdigest()),status,max(1,until-time.time()))
    print(f"Gemini {model} {status}: {'daily reset' if daily else 'cooldown'}; no repeated request during wait")

def blocked(model):
    status=get(key("daily-limit",model,hashlib.sha256(os.environ.get("GEMINI_API_KEY","").encode()).hexdigest()))
    if status: return status
    until,status=_cooldowns.get(model,(0,0))
    return status if time.time()<until else None
