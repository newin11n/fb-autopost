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
_busy = Counter()          # consecutive 503s per model, to back off a little longer each time
_last_call = {}

# Waiting is off unless the caller turns it on: the hourly news job can afford to wait
# out a short "model busy" spell, the 5-minute live-match job cannot.
_wait_left = 0.0
_wait_deadline = 0.0
_waited = 0.0
MAX_ONE_WAIT = 100         # never sit through a longer cooldown than this
MIN_GAP = 4.2              # seconds between calls to one model (free tier is limited per minute)

def record(model,status):
    _requests[(model,status)] += 1

def allow_waiting(total, run_for):
    """Allow up to `total` seconds of waiting, and none once `run_for` seconds have passed."""
    global _wait_left, _wait_deadline
    _wait_left = max(0.0, float(total))
    _wait_deadline = time.time() + run_for

def waited():
    return _waited

def _sleep(seconds):
    global _wait_left, _waited
    seconds = max(0.0, seconds)
    if seconds > _wait_left or time.time() + seconds > _wait_deadline:
        return False
    time.sleep(seconds)
    _wait_left -= seconds
    _waited += seconds
    return True

def wait_ready(models):
    """Every model just failed. Wait for the first one that is only briefly busy.
    False = nothing worth waiting for (daily quota gone, long cooldown, or no waiting time left)."""
    now = time.time()
    waits = []
    for m in models:
        if blocked(m) and not daily_blocked(m):
            waits.append(_cooldowns[m][0] - now)
    if not waits or min(waits) > MAX_ONE_WAIT:
        return False
    return _sleep(min(waits) + 0.5)

def pace(model):
    gap = _last_call.get(model, 0) + MIN_GAP - time.time()
    if gap > 0:
        _sleep(gap)
    _last_call[model] = time.time()

def network_error(model, timed_out):
    # A timeout costs 40-90 s of the run, so do not try that model again for a while.
    _cooldowns[model] = (time.time() + (300 if timed_out else 20), "network")

def report():
    if _waited:
        print(f"Gemini waiting: {_waited:.0f} s")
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
    if status==200: _busy[model]=0
    if status not in (429,503): return
    try:
        err=response.json().get("error",{})
        details=err.get("details",[])
    except (ValueError,AttributeError):
        details=[]
    if status==503: _busy[model]+=1
    delay=65 if status==429 else min(30*max(1,_busy[model]),90)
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

def daily_blocked(model):
    return get(key("daily-limit",model,hashlib.sha256(os.environ.get("GEMINI_API_KEY","").encode()).hexdigest()))

def blocked(model):
    status=daily_blocked(model)
    if status: return status
    until,status=_cooldowns.get(model,(0,0))
    return status if time.time()<until else None
