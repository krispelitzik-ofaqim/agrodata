# -*- coding: utf-8 -*-
"""AgroData local server + live-quote proxy (Yahoo Finance v8). Serves web/ and /api/quote."""
import http.server, socketserver, json, urllib.request, urllib.parse, time, threading, os, re, base64, datetime, concurrent.futures

HERE = os.path.dirname(os.path.abspath(__file__))
WEB  = os.path.join(HERE, "web")

# Israel local time — Railway/servers run in UTC; stamp records in Asia/Jerusalem.
try:
    from zoneinfo import ZoneInfo
    _IL_TZ = ZoneInfo("Asia/Jerusalem")
except Exception:
    _IL_TZ = None
def il_now():
    if _IL_TZ is not None:
        return datetime.datetime.now(_IL_TZ)
    # fallback: Israel is UTC+3 during DST (Mar–Oct), UTC+2 otherwise
    m = datetime.datetime.utcnow().month
    return datetime.datetime.utcnow() + datetime.timedelta(hours=3 if 3 <= m <= 10 else 2)
PORT = int(os.environ.get("PORT", 8787))   # Render מזריק PORT; מקומית 8787
HOST = os.environ.get("HOST", "127.0.0.1") # באחסון נגדיר HOST=0.0.0.0
CACHE = {}; TTL = 60; LOCK = threading.Lock()

def _resolve_data_dir():
    """Pick a writable data dir: prefer DATA_DIR (persistent volume); fall back to HERE if not writable."""
    cand = os.environ.get("DATA_DIR", HERE)
    for d in (cand, HERE):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".wtest")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            if d != cand:
                print("WARN: DATA_DIR '%s' not writable — falling back to %s (data will NOT persist across deploys)" % (cand, d))
            return d
        except Exception as e:
            print("WARN: data dir '%s' not writable: %s" % (d, e))
    return HERE
DATA_DIR = _resolve_data_dir()

# ---- native discussion board (name + message, no login) ----
COMMENTS_FILE = os.path.join(DATA_DIR, "comments.json")
CLOCK = threading.Lock()
def load_comments():
    try:
        with open(COMMENTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []
def save_comments(items):
    with open(COMMENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False)
APPS_FILE = os.path.join(DATA_DIR, "applications.json")
def save_application(data):
    rec = {}
    for k in ("name", "email", "phone", "role", "linkedin", "company", "website", "sector",
              "stage", "founded", "location", "about", "problem", "amount", "valuation",
              "use", "instrument", "equity", "shares", "notes"):
        rec[k] = str(data.get(k, ""))[:2000]
    f = data.get("file")
    if isinstance(f, dict) and f.get("data"):
        try:
            m = re.match(r"data:[^;]+;base64,(.+)$", f.get("data"), re.S)
            if m:
                raw = base64.b64decode(m.group(1))
                if len(raw) <= 8 * 1024 * 1024:
                    updir = os.path.join(WEB, "uploads", "apply")
                    os.makedirs(updir, exist_ok=True)
                    ext = re.sub(r"[^a-zA-Z0-9]", "", (f.get("name", "file").rsplit(".", 1) + ["bin"])[-1])[:5] or "bin"
                    fn = "app" + str(int(time.time())) + "_" + os.urandom(4).hex() + "." + ext
                    with open(os.path.join(updir, fn), "wb") as fh:
                        fh.write(raw)
                    rec["file"] = "uploads/apply/" + fn
                    rec["file_name"] = str(f.get("name", ""))[:120]
        except Exception:
            pass
    rec["ts"] = int(time.time())
    with CLOCK:
        try:
            items = json.load(open(APPS_FILE, encoding="utf-8"))
        except Exception:
            items = []
        items.append(rec)
        json.dump(items, open(APPS_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    return rec

# ---- AgroInvest crowdfunding ----
CAMP_FILE = os.path.join(DATA_DIR, "campaigns.json")
def load_campaigns():
    try:
        return json.load(open(CAMP_FILE, encoding="utf-8"))
    except Exception:
        return None
def save_campaigns(items):
    json.dump(items, open(CAMP_FILE, "w", encoding="utf-8"), ensure_ascii=False)
def seed_campaigns():
    now = int(time.time()); day = 86400
    seed = [
     {"id":"c_solar","title":"חממה סולארית חכמה לנגב","cat":"אנרגיה וסביבה","owner":"אגרו-סולאר בע\"מ",
      "tagline":"חממה אוטונומית שמייצרת את החשמל שלה ומגדלת ירקות כל השנה במים ממוחזרים.",
      "story":"פיילוט באופקים: חממה 1,000 מ\"ר עם פאנלים דו-פנים, בקרת אקלים AI והשקיה במחזור סגור. המטרה — 40% חיסכון אנרגיה ופי-3 יבול. הכספים ישמשו להקמת החממה הראשונה ולניטור שנה מלאה.",
      "image":"https://loremflickr.com/800/500/greenhouse,solar/all","video":"OYcfk03NBcs",
      "goal":250000,"raised":168400,"backers":214,"deadline":now+18*day,"contact":"solar@agro.il",
      "rewards":[{"amount":100,"title":"תומך","desc":"עדכונים מהשטח + שם בעמוד התודות"},
                 {"amount":500,"title":"שותף","desc":"סל ירקות מהקציר הראשון + סיור בחממה"},
                 {"amount":2500,"title":"משקיע-מייסד","desc":"תג מייסד, ביקור VIP ודו\"ח תוצאות מלא"}]},
     {"id":"c_drone","title":"רחפן ניטור מחלות לגד\"ש","cat":"רחפנים ו-AI","owner":"SkyAgro",
      "tagline":"רחפן שמזהה מחלות ומזיקים 10 ימים לפני העין האנושית, וחוסך ריסוס מיותר.",
      "story":"מצלמה מולטי-ספקטרלית + מודל AI שסורק שדות ומתריע נקודתית. גיוס לפיתוח הדור הבא ולפיילוט אצל 20 מגדלים.",
      "image":"https://loremflickr.com/800/500/drone,field/all","video":"","goal":180000,"raised":92300,"backers":131,
      "deadline":now+27*day,"contact":"fly@skyagro.il",
      "rewards":[{"amount":150,"title":"חבר קהילה","desc":"גישה מוקדמת לדוחות הניטור"},
                 {"amount":1000,"title":"מגדל-פיילוט","desc":"סריקת שדה חינם לעונה שלמה"}]},
     {"id":"c_algae","title":"חוות אצות ספירולינה עירונית","cat":"פוד-טק","owner":"BlueGreen Foods",
      "tagline":"חלבון-על בר-קיימא מגדלים באמצע העיר, בפוטוביוריאקטורים קומפקטיים.",
      "story":"מערכת מודולרית לגידול ספירולינה טרייה לצריכה מקומית — ללא קרקע וכמעט ללא מים. הכספים להרחבת קו הייצור.",
      "image":"https://loremflickr.com/800/500/algae,green/all","video":"","goal":120000,"raised":120000,"backers":298,
      "deadline":now+5*day,"contact":"hello@bluegreen.il",
      "rewards":[{"amount":80,"title":"טועם","desc":"אריזת ספירולינה טרייה"},
                 {"amount":600,"title":"מאמץ","desc":"מנוי חודשי לשנה + סדנת תזונה"}]},
     {"id":"c_robot","title":"רובוט קטיף אוטונומי לחממות","cat":"רובוטיקה","owner":"HarvestBot",
      "tagline":"זרוע רובוטית עם ראייה ממוחשבת שקוטפת עגבניות ופלפלים 24/7 — פותרת את מחסור העובדים.",
      "story":"מחסור חמור בידיים עובדות מייקר את התוצרת. הרובוט שלנו מזהה פרי בשל, קוטף בעדינות וממיין — בעלות של שליש מעבודת אדם. הגיוס למימון 5 רובוטים לפיילוט אצל מגדלים בבשור ובערבה.",
      "image":"https://loremflickr.com/800/500/robot,greenhouse/all","video":"","goal":320000,"raised":141200,"backers":176,
      "deadline":now+22*day,"contact":"team@harvestbot.il",
      "rewards":[{"amount":120,"title":"עוקב","desc":"עדכוני פיתוח + סרטוני קטיף"},
                 {"amount":1800,"title":"מגדל-פיילוט","desc":"עדיפות בתור לפיילוט + הדרכה"}]},
     {"id":"c_seeds","title":"בנק זרעי מורשת קהילתי","cat":"זרעים וגנטיקה","owner":"עמותת זרעי הארץ",
      "tagline":"שימור זני ירקות ותבלינים מקומיים בסכנת הכחדה — בנק זרעים פתוח לקהילה.",
      "story":"עשרות זני מורשת נעלמים. אנו אוספים, מרבים ומחלקים זרעים פתוחי-האבקה לחקלאים ולגננים, עם מאגר ידע דיגיטלי. הכספים להקמת חדר קירור, מעבדת נביטה ופלטפורמת שיתוף.",
      "image":"https://loremflickr.com/800/500/seeds,vegetables/all","video":"","goal":90000,"raised":38700,"backers":163,
      "deadline":now+34*day,"contact":"seeds@zeraim.il",
      "rewards":[{"amount":60,"title":"גנן","desc":"ערכת 5 זני מורשת לגינה"},
                 {"amount":360,"title":"שומר זרעים","desc":"ערכה מורחבת + סדנת ריבוי זרעים"}]},
     {"id":"c_vertical","title":"חוות ירק אנכית עירונית","cat":"חקלאות עירונית","owner":"UrbanGreens",
      "tagline":"עלים טריים גדלים בלב העיר, קרוב לצרכן, בלי קרקע וכמעט בלי מים.","story":"מדפי גידול הידרופוניים בקומות עם תאורת LED חכמה. הכספים להקמת חוות הדגל הראשונה.",
      "image":"https://loremflickr.com/800/500/vertical,farm/all","video":"","goal":140000,"raised":51000,"backers":88,"deadline":now+29*day,"contact":"u@urbangreens.il",
      "rewards":[{"amount":70,"title":"תומך","desc":"סל עלים טרי"},{"amount":500,"title":"שותף","desc":"מנוי חודשי + סיור"}]},
     {"id":"c_bee","title":"כוורות חכמות לדבש הנגב","cat":"אנרגיה וסביבה","owner":"BeeSmart",
      "tagline":"חיישנים שמנטרים את בריאות הכוורת ומגדילים תנובת דבש ב-30%.","story":"מערכת ניטור IoT לכוורתנים — טמפרטורה, משקל ורעש. גיוס להרחבה ל-200 כוורות.",
      "image":"https://loremflickr.com/800/500/bee,honey/all","video":"","goal":75000,"raised":41800,"backers":142,"deadline":now+16*day,"contact":"b@beesmart.il",
      "rewards":[{"amount":90,"title":"אוהב דבש","desc":"צנצנת דבש נגב"},{"amount":450,"title":"מאמץ כוורת","desc":"כוורת על שמך + דבש שנתי"}]},
     {"id":"c_water","title":"בקרת השקיה חכמה מבוססת AI","cat":"השקיה ומים","owner":"AquaMind",
      "tagline":"אלגוריתם שמחליט מתי וכמה להשקות — חיסכון של 35% מים ויבול גבוה יותר.","story":"חיבור לחיישני קרקע ותחזית מזג אוויר. גיוס לפיתוח והרחבת פיילוטים.",
      "image":"https://loremflickr.com/800/500/irrigation,water/all","video":"","goal":200000,"raised":77500,"backers":109,"deadline":now+31*day,"contact":"a@aquamind.il",
      "rewards":[{"amount":110,"title":"עוקב","desc":"גישה מוקדמת לאפליקציה"},{"amount":1200,"title":"מגדל-פיילוט","desc":"התקנה חינם לחלקה"}]},
     {"id":"c_mush","title":"חוות פטריות גורמה","cat":"פוד-טק","owner":"FungiFarm",
      "tagline":"פטריות מאכל מיוחדות (שיטאקה, צדפה, רעמת האריה) בגידול מבוקר מקומי.","story":"מצע גידול ממחזור פסולת חקלאית. גיוס להקמת חדרי גידול ומעבדה.",
      "image":"https://loremflickr.com/800/500/mushroom,farm/all","video":"","goal":85000,"raised":29400,"backers":74,"deadline":now+25*day,"contact":"m@fungifarm.il",
      "rewards":[{"amount":75,"title":"טועם","desc":"סל פטריות טרי"},{"amount":420,"title":"מגדל ביתי","desc":"ערכת גידול ביתית + ליווי"}]},
     {"id":"c_olive","title":"שיקום כרם זיתים עתיק","cat":"כללי","owner":"משפחת אבו-חמד",
      "tagline":"החייאת מטע זיתים בן 300 שנה והפקת שמן זית כתית מעולה.","story":"גיזום, השקיה ובית בד קהילתי. הכספים לשיקום העצים ולציוד הפקה.",
      "image":"https://loremflickr.com/800/500/olive,tree/all","video":"","goal":65000,"raised":52100,"backers":211,"deadline":now+9*day,"contact":"o@olivefarm.il",
      "rewards":[{"amount":85,"title":"אוהב שמן","desc":"בקבוק שמן זית מהבציר"},{"amount":390,"title":"מאמץ עץ","desc":"עץ על שמך + שמן שנתי"}]},
     {"id":"c_fish","title":"אקוופוניקה קהילתית","cat":"פוד-טק","owner":"AquaLoop",
      "tagline":"מערכת שמגדלת דגים וירקות יחד במחזור מים סגור, לקהילה עירונית.","story":"חממת אקוופוניקה חינוכית-מסחרית. גיוס להקמה ולתוכנית חינוכית.",
      "image":"https://loremflickr.com/800/500/aquaponics,fish/all","video":"","goal":110000,"raised":33600,"backers":91,"deadline":now+37*day,"contact":"a@aqualoop.il",
      "rewards":[{"amount":95,"title":"חבר","desc":"סל ירקות + סיור"},{"amount":550,"title":"שותף","desc":"שם על הקיר + סדנה"}]},
     {"id":"c_past","title":"מייבש שמש לתוצרת חקלאית","cat":"אנרגיה וסביבה","owner":"SunDry",
      "tagline":"ייבוש פירות וירקות באנרגיית שמש — הארכת חיי מדף בלי חשמל.","story":"קמפיין שהסתיים ולא הגיע ליעד — דוגמה לסטטוס ׳לא הצליח׳.",
      "image":"https://loremflickr.com/800/500/dried,fruit/all","video":"","goal":100000,"raised":42000,"backers":97,
      "deadline":now-4*day,"contact":"s@sundry.il",
      "rewards":[{"amount":80,"title":"תומך","desc":"חבילת פירות מיובשים"}]}]
    save_campaigns(seed); return seed
def list_campaigns():
    items = load_campaigns()
    if items is None:
        items = seed_campaigns()
    now = int(time.time())
    out = []
    for c in items:
        d = dict(c)
        goal = max(1, int(c.get("goal", 1)))
        d["pct"] = min(100, round(int(c.get("raised", 0)) * 100 / goal))
        left = int(c.get("deadline", now)) - now
        d["daysleft"] = max(0, left // 86400)
        d.pop("contact", None)
        out.append(d)
    out.sort(key=lambda x: x.get("pct", 0), reverse=True)
    return {"items": out}
def create_campaign(data):
    items = load_campaigns()
    if items is None:
        items = seed_campaigns()
    img = data.get("image")
    imgpath = ""
    if isinstance(img, str) and img.startswith("data:"):
        imgpath = save_image(img) or ""
    elif isinstance(img, str):
        imgpath = img[:400]
    try:
        goal = max(1000, min(5000000, int(float(data.get("goal") or 0))))
    except Exception:
        goal = 50000
    try:
        days = max(1, min(120, int(float(data.get("days") or 30))))
    except Exception:
        days = 30
    rewards = []
    for r in (data.get("rewards") or [])[:6]:
        try:
            rewards.append({"amount": int(float(r.get("amount") or 0)),
                            "title": str(r.get("title", ""))[:60],
                            "desc": str(r.get("desc", ""))[:200]})
        except Exception:
            pass
    vid = str(data.get("video", ""))[:200]
    m = re.search(r"(?:v=|youtu\.be/|embed/)([A-Za-z0-9_-]{11})", vid)
    if m:
        vid = m.group(1)
    c = {"id": "u_" + os.urandom(5).hex(),
         "title": str(data.get("title", ""))[:120] or "קמפיין ללא שם",
         "cat": str(data.get("cat", ""))[:40] or "כללי",
         "owner": str(data.get("owner", ""))[:80],
         "tagline": str(data.get("tagline", ""))[:200],
         "story": str(data.get("story", ""))[:4000],
         "image": imgpath, "video": vid,
         "goal": goal, "raised": 0, "backers": 0,
         "deadline": int(time.time()) + days * 86400,
         "contact": str(data.get("contact", ""))[:120], "rewards": rewards,
         "ts": int(time.time())}
    with CLOCK:
        items.append(c); items = items[-200:]; save_campaigns(items)
    return c
def pledge_campaign(cid, amount, name):
    try:
        amount = max(1, min(1000000, int(float(amount))))
    except Exception:
        return None
    with CLOCK:
        items = load_campaigns()
        if items is None:
            return None
        hit = None
        for c in items:
            if c.get("id") == cid:
                c["raised"] = int(c.get("raised", 0)) + amount
                c["backers"] = int(c.get("backers", 0)) + 1
                hit = c; break
        if not hit:
            return None
        save_campaigns(items)
    goal = max(1, int(hit.get("goal", 1)))
    return {"ok": True, "raised": hit["raised"], "backers": hit["backers"],
            "pct": min(100, round(hit["raised"] * 100 / goal))}

def save_image(dataurl):
    try:
        m = re.match(r"data:image/(png|jpe?g|gif|webp);base64,(.+)$", dataurl or "", re.I | re.S)
        if not m:
            return None
        ext = m.group(1).lower().replace("jpeg", "jpg")
        raw = base64.b64decode(m.group(2))
        if len(raw) > 4 * 1024 * 1024:   # 4MB cap
            return None
        updir = os.path.join(WEB, "uploads")
        os.makedirs(updir, exist_ok=True)
        fn = "c" + str(int(time.time())) + "_" + os.urandom(4).hex() + "." + ext
        with open(os.path.join(updir, fn), "wb") as f:
            f.write(raw)
        return "uploads/" + fn
    except Exception:
        return None

# ===== Strategic Process 2040 — shared documents library =====
DOCS_FILE = os.path.join(DATA_DIR, "strategy_docs.json")

def load_docs():
    try:
        with open(DOCS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_docs(items):
    with open(DOCS_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False)

# ---- Google Drive bridge (Apps Script Web App) — persistent deliverables ----
DRIVE_WEBAPP_URL = os.environ.get(
    "DRIVE_WEBAPP_URL",
    "https://script.google.com/macros/s/AKfycbw-Vn-JNILrtXtyGIi1xZmbswdVqpA1vWzO1RpkQcjPYXvWDzK1RiXsh0BAW-JDcAnc_w/exec")

# The Apps Script /exec endpoint 404s intermittently (Google routing), so every
# read retries a few times before giving up, and drive_list keeps a last-known-good
# cache in memory so a momentary failure never blanks the library.
_DRIVE_CACHE = []

def drive_list():
    global _DRIVE_CACHE
    last = None
    for _ in range(5):
        try:
            req = urllib.request.Request(DRIVE_WEBAPP_URL, headers={"User-Agent": "AgroData"})
            with urllib.request.urlopen(req, timeout=25) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            docs = j.get("docs", [])
            if docs:
                _DRIVE_CACHE = docs
            return docs
        except Exception as e:
            last = e
    if _DRIVE_CACHE:
        print("drive_list retries failed, serving cache:", last)
        return _DRIVE_CACHE
    raise last if last else RuntimeError("drive_list failed")

def drive_send(payload):
    data = json.dumps(payload).encode("utf-8")
    last = None
    for _ in range(4):
        try:
            req = urllib.request.Request(DRIVE_WEBAPP_URL, data=data,
                headers={"Content-Type": "application/json", "User-Agent": "AgroData"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 404:   # only a 404 (routing) is safe to retry;
                raise           # anything else may mean the doc was already created
    raise last if last else RuntimeError("drive_send failed")

def drive_content(doc_id):
    sep = "&" if "?" in DRIVE_WEBAPP_URL else "?"
    url = DRIVE_WEBAPP_URL + sep + "id=" + urllib.parse.quote(doc_id)
    last = None
    for _ in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AgroData"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
    raise last if last else RuntimeError("drive_content failed")

# --- visit counter: fast in-memory count, persisted to Apps Script Script Properties ---
_VISITS_LOCK = threading.Lock()
_VISITS_TOTAL = 0        # authoritative total (loaded from Drive at startup)
_VISITS_PENDING = 0      # hits counted but not yet flushed to Drive
_VISITS_TODAY = 0        # best-effort, in-memory only (resets on server restart)
_VISITS_TODAY_DAY = ""
_UNIQUE_TOTAL = set()    # distinct visitor IPs since server start (in-memory)
_UNIQUE_TODAY = set()    # distinct visitor IPs today (in-memory)
# Daily counters survive deploys: kept on the persistent volume (DATA_DIR), IPs stored hashed
_DAYSTATS_FILE = os.path.join(DATA_DIR, "visits_day.json")
def _ip_h(ip):
    import hashlib as _h
    return _h.sha256(("agro-ip::" + ip).encode()).hexdigest()[:16]
def _daystats_load():
    global _VISITS_TODAY, _VISITS_TODAY_DAY
    try:
        with open(_DAYSTATS_FILE, "r", encoding="utf-8") as f:
            j = json.load(f)
        _UNIQUE_TOTAL.update(j.get("uniqueTotal", []))
        if j.get("day") == il_now().strftime("%Y-%m-%d"):
            _VISITS_TODAY_DAY = j["day"]; _VISITS_TODAY = int(j.get("today", 0))
            _UNIQUE_TODAY.update(j.get("uniqueToday", []))
    except Exception as e:
        print("daystats load:", e)
def _daystats_saver():
    last = None
    while True:
        time.sleep(15)
        try:
            with _VISITS_LOCK:
                snap = {"day": _VISITS_TODAY_DAY, "today": _VISITS_TODAY,
                        "uniqueToday": sorted(_UNIQUE_TODAY), "uniqueTotal": sorted(_UNIQUE_TOTAL)}
            key = (snap["day"], snap["today"], len(snap["uniqueTotal"]))
            if key != last:
                tmp = _DAYSTATS_FILE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(snap, f)
                os.replace(tmp, _DAYSTATS_FILE); last = key
        except Exception as e:
            print("daystats save:", e)

def drive_visits_probe():
    """Return (supported, total). supported is True only once the Apps Script stats
    endpoint is deployed — an old script echoes the file list ('docs'), so we refuse
    to POST visits_add against it (that would create junk Docs)."""
    sep = "&" if "?" in DRIVE_WEBAPP_URL else "?"
    url = DRIVE_WEBAPP_URL + sep + "stats=1"
    last = None
    for _ in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AgroData"})
            with urllib.request.urlopen(req, timeout=25) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            if "docs" in j:            # old script ignored stats=1 and listed files
                return (False, 0)
            return (True, int(j.get("total", 0)))
        except Exception as e:
            last = e
    raise last if last else RuntimeError("visits_probe failed")

def drive_visits_add(n):
    data = json.dumps({"action": "visits_add", "n": int(n)}).encode("utf-8")
    last = None
    for _ in range(4):
        try:
            req = urllib.request.Request(DRIVE_WEBAPP_URL, data=data,
                headers={"Content-Type": "application/json", "User-Agent": "AgroData"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return int(json.loads(r.read().decode("utf-8", "replace")).get("total", 0))
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 404:
                raise
    raise last if last else RuntimeError("visits_add failed")

def visits_bump(ip=None):
    global _VISITS_TOTAL, _VISITS_PENDING, _VISITS_TODAY, _VISITS_TODAY_DAY
    with _VISITS_LOCK:
        d = il_now().strftime("%Y-%m-%d")
        if d != _VISITS_TODAY_DAY:
            _VISITS_TODAY_DAY = d; _VISITS_TODAY = 0; _UNIQUE_TODAY.clear()
        _VISITS_TOTAL += 1
        _VISITS_PENDING += 1
        _VISITS_TODAY += 1
        if ip:
            h = _ip_h(ip)
            _UNIQUE_TOTAL.add(h)
            _UNIQUE_TODAY.add(h)

def _visits_flusher():
    global _VISITS_TOTAL, _VISITS_PENDING
    supported = False
    try:
        supported, t = drive_visits_probe()
        if supported:
            with _VISITS_LOCK:
                _VISITS_TOTAL = t + _VISITS_PENDING
            print("visits loaded from Drive:", t)
        else:
            print("visits: Apps Script stats endpoint not deployed yet — counting in memory only, no writes")
    except Exception as e:
        print("visits initial probe failed:", e)
    while True:
        time.sleep(45)
        if not supported:                      # keep probing until the script is redeployed
            try:
                supported, t = drive_visits_probe()
                if supported:
                    with _VISITS_LOCK:
                        _VISITS_TOTAL = t + _VISITS_PENDING
                    print("visits: stats endpoint now live, base total =", t)
            except Exception:
                pass
            if not supported:
                continue
        with _VISITS_LOCK:
            n = _VISITS_PENDING
        if n <= 0:
            continue
        try:
            total = drive_visits_add(n)
            with _VISITS_LOCK:
                _VISITS_PENDING -= n
                if total > _VISITS_TOTAL:
                    _VISITS_TOTAL = total
        except Exception as e:
            print("visits flush failed, will retry:", e)   # keep pending for next cycle

def repo_context(question, max_docs=3):
    """Pull the most relevant deliverables from the Drive repository as context for the AI."""
    try:
        docs = [d for d in drive_list() if "document" in (d.get("url") or "")]
    except Exception as e:
        print("repo_context list fail:", e); return ""
    words = [w for w in re.split(r"\W+", question or "") if len(w) >= 3]
    def score(d):
        t = d.get("title", "")
        return sum(1 for w in words if w in t)
    docs.sort(key=lambda d: (score(d), d.get("ts", 0)), reverse=True)
    blocks = []
    for d in docs[:max_docs]:
        try:
            c = (drive_content(d["id"]).get("content") or "").strip()
        except Exception:
            c = ""
        if c:
            blocks.append("• " + (d.get("title") or "") + ":\n" + c[:2000])
    if not blocks:
        return ""
    return ("== מאגר הידע האסטרטגי · רקע מהתוצרים הקיימים ==\n" +
            "\n\n".join(blocks) +
            "\n== סוף הרקע · ענה תוך התבססות על הרקע כשרלוונטי ==\n\n")

def save_docfile(dataurl, name):
    try:
        m = re.match(r"data:([^;]+);base64,(.+)$", dataurl or "", re.S)
        if not m:
            return ""
        raw = base64.b64decode(m.group(2))
        if len(raw) > 20 * 1024 * 1024:   # 20MB cap
            return ""
        safe = re.sub(r"[^A-Za-z0-9._\-]", "_", (name or "file"))[:60] or "file"
        fn = str(int(time.time() * 1000)) + "_" + os.urandom(3).hex() + "_" + safe
        updir = os.path.join(WEB, "uploads", "strategy")
        os.makedirs(updir, exist_ok=True)
        with open(os.path.join(updir, fn), "wb") as f:
            f.write(raw)
        return "uploads/strategy/" + fn
    except Exception:
        return ""

def add_comment(name, text, image=None, parent=None):
    name = (name or "").strip()[:40] or "אנונימי"
    text = (text or "").strip()[:1000]
    img = save_image(image) if image else None
    if not text and not img:
        return None
    item = {"id": os.urandom(6).hex(), "name": name, "text": text, "ts": int(time.time())}
    if img:
        item["img"] = img
    with CLOCK:
        items = load_comments()
        parent = (parent or "").strip()[:16]
        if parent and any(c.get("id") == parent for c in items):
            item["parent"] = parent
        items.append(item)
        items = items[-800:]
        save_comments(items)
    return item

def fetch_symbol(sym):
    now = time.time()
    with LOCK:
        if sym in CACHE and now - CACHE[sym][0] < TTL:
            return CACHE[sym][1]
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=1mo"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=10))
        res = d["chart"]["result"][0]; m = res["meta"]
        closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
        price = m.get("regularMarketPrice") or (closes[-1] if closes else None)
        prev  = m.get("chartPreviousClose") or m.get("previousClose") or (closes[-2] if len(closes) > 1 else price)
        out = {"symbol": sym, "price": price, "prev": prev, "series": closes[-24:], "currency": m.get("currency", "")}
    except Exception as e:
        out = {"symbol": sym, "error": str(e)[:100]}
    with LOCK:
        CACHE[sym] = (now, out)
    return out

BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
_OGSEM = threading.Semaphore(6)
GNCACHE = {}
def resolve_gnews(u):
    """Google News redirect link -> real publisher article URL (for authentic og:image)."""
    if "news.google.com" not in u or "/articles/" not in u:
        return u
    with LOCK:
        if u in GNCACHE:
            return GNCACHE[u]
    real = u
    try:
        art = u.split("/articles/")[1].split("?")[0]
        req = urllib.request.Request(u, headers={"User-Agent": BROWSER_UA})
        html = urllib.request.urlopen(req, timeout=12).read(900000).decode("utf-8", "ignore")
        sig = re.search(r'data-n-a-sg="([^"]+)"', html)
        ts = re.search(r'data-n-a-ts="([^"]+)"', html)
        if sig and ts:
            inner = ('["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,'
                     'null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],"%s",%s,"%s"]'
                     % (art, ts.group(1), sig.group(1)))
            body = "f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner]]]))
            r = urllib.request.urlopen(urllib.request.Request(
                "https://news.google.com/_/DotsSplashUi/data/batchexecute",
                data=body.encode(),
                headers={"User-Agent": BROWSER_UA,
                         "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}),
                timeout=10).read().decode("utf-8", "ignore")
            tail = r.split("garturlres")[-1] if "garturlres" in r else r
            m = re.search(r'(https?://[^"\\]+)', tail)
            if m:
                real = m.group(1).replace("\\u003d", "=").replace("\\u0026", "&").rstrip("\\")
    except Exception:
        pass
    with LOCK:
        GNCACHE[u] = real
    return real

OGCACHE = {}; OGTTL = 3600
def fetch_ogimage(u):
    now = time.time()
    with LOCK:
        if u in OGCACHE and now - OGCACHE[u][0] < OGTTL:
            return OGCACHE[u][1]
    # limit concurrent decodes so Google doesn't rate-limit under the initial request storm
    with _OGSEM:
        with LOCK:   # re-check: another thread may have resolved it while we queued
            if u in OGCACHE and time.time() - OGCACHE[u][0] < OGTTL:
                return OGCACHE[u][1]
        return _fetch_ogimage_inner(u)

def _fetch_ogimage_inner(u):
    now = time.time()
    img = None; title = None; desc = None
    def meta(raw, key):
        for p in (r'<meta[^>]+property=["\']'+key+r'["\'][^>]+content=["\']([^"\']+)',
                  r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']'+key+r'["\']',
                  r'<meta[^>]+name=["\']'+key+r'["\'][^>]+content=["\']([^"\']+)'):
            m = re.search(p, raw, re.I)
            if m:
                return m.group(1).replace("&amp;", "&").strip()
        return None
    target = resolve_gnews(u)
    try:
        req = urllib.request.Request(target, headers={"User-Agent": BROWSER_UA})
        raw = urllib.request.urlopen(req, timeout=10).read(600000).decode("utf-8", "ignore")
        im = meta(raw, "og:image") or meta(raw, "og:image:url") or meta(raw, "twitter:image")
        if im: img = urllib.parse.urljoin(target, im)
        title = meta(raw, "og:title") or meta(raw, "twitter:title")
        desc = meta(raw, "og:description") or meta(raw, "description") or meta(raw, "twitter:description")
        if not title:
            mt = re.search(r'<title[^>]*>([^<]+)</title>', raw, re.I)
            if mt: title = mt.group(1).strip()
    except Exception:
        pass
    out = {"url": u, "image": img, "title": title, "desc": desc}
    with LOCK:
        OGCACHE[u] = (now, out)
    return out

def prewarm_og(items):
    """Resolve og:images for news items in the background so client requests hit warm cache."""
    links = [it.get("link") for it in (items or []) if it.get("link")]
    if not links:
        return
    def worker(shard):
        for lk in shard:
            try:
                fetch_ogimage(lk)
            except Exception:
                pass
    N = 6
    for i in range(N):
        shard = links[i::N]
        if shard:
            threading.Thread(target=worker, args=(shard,), daemon=True).start()

GEMINI_KEY   = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
KB = (
 "== מי אנחנו ==\n"
 "AgroData (Ofakim AgroData Center) = זירת האגרו-טק של ישראל, מרכז נתונים+מחקר+ידע חקלאי, שבסיסו בעיר אופקים שבנגב (״בירת האגרו-טק של ישראל״). מנועים: מאגר נתונים (AgroLake), אנליטיקת AI (AgroMind), חדשות (AgroPulse), מחקר (AgroScholar), חיישנים, מפות (AgroMap), חברות (AgroDirectory), כתבי עת (AgroLibrary), כנסים (AgroExpo), סחר בינלאומי (AgroTrade), המדען הראשי וחממות (AgroLabs), מו״פים (AgroRnD), חינוך וקהילה. זירה פיננסית: AgroBank/Invest/Stock (מדדים חיים מ-Yahoo)/Venture/Launch/Capital.\n"
 "== חברות אגרו-טק ישראליות (לפי תחום ומה עושות) ==\n"
 "השקיה ומים: נטפים (חלוצת הטפטוף, קיבוץ חצרים, #1 עולמי), Rivulis, NaanDanJain, N-Drip (טפטוף בכוח הכובד), SupPlant (השקיה מבוססת AI), Manna, Amiad (סינון מים), Bermad (שסתומים). "
 "חישה וחקלאות מדייקת: CropX (חיישני קרקע), Phytech (ניטור צמח), Prospera/Valmont (AI לגידולים), Taranis (הדמיה אווירית), SeeTree (מטעים), Agritask, Agmatix/ICL, Saturas (חיישן גזע), Viridix. "
 "רובוטיקה ואוטומציה: Tevel (רחפני קטיף), FFRobotics (רובוט קטיף), Metomotion (רובוט חממות), Blue White Robotics (טרקטור אוטונומי), Greeneye (ריסוס מדייק AI), Fieldin, BeeHero+Beewise (האבקה/כוורת רובוטית), Edete. "
 "זרעים וגנטיקה: Evogene (ביולוגיה חישובית), Equinom (השבחה לחלבון), Hazera, Rahan Meristem, Salicrop, Kaiima. "
 "דשן והגנת הצומח: ICL (דשנים, אשלג, ים המלח), ADAMA (הגנת הצומח), Haifa Group (ניטרט), Groundwork BioAg (מיקוריזה). "
 "פוד-טק וחלבון חלופי: Aleph Farms + Believer Meats (בשר מתורבת), Redefine Meat (בשר צמחי בהדפסת 3D), Remilk+Imagindairy (חלב מתסיסה), Steakholder, InnovoPro (חלבון חומוס). "
 "חקלאות ימית: AquaMaof, BioFishency. עירונית/אנכית: Vertical Field, Growee.\n"
 "== מוסדות מחקר ואקדמיה ==\n"
 "מכון ויצמן (רחובות), הפקולטה לחקלאות מזון וסביבה ע״ש רוברט סמית (רחובות, האונ׳ העברית), אוניברסיטת בן-גוריון (מכוני בלאושטיין, שדה בוקר), מכון וולקני/ARO (ראשל״צ, זרוע המחקר של משרד החקלאות), מיג״ל (קרית שמונה), הטכניון, אונ׳ ת״א, מו״פ ערבה, מו״פ רמת נגב, מו״פ צפון.\n"
 "== המדען הראשי וחממות ==\n"
 "רשות החדשנות (לשעבר לשכת המדען הראשי) + המדען הראשי במשרד החקלאות. חממות אגרי-פוד-טק: Fresh Start (פוד-טק, קרית שמונה, שותפים תנובה/טמפו), The Kitchen (שטראוס, אשדוד), Trendlines Agrifood (מסגב), Millennium Food-Tech (ת״א), Arava Innovation (ערבה), Capital Nature, Incubit (אלביט), NGT3 (נצרת).\n"
 "== החלטות ממשלה רלוונטיות ==\n"
 "החלטה 207 (רפורמה בחקלאות והוזלת יוקר מחיה), 2397 (פיתוח הנגב), 3079 (מו״פ חקלאי וחממות), 542 (מים לחקלאות), 4028 (ביטחון תזונתי ומאגר נתונים), חוק הגנת הפרטיות (תיקון 13), 1145 (עידוד יצוא), data.gov.il (נתונים פתוחים).\n"
 "== סחר בינלאומי ==\n"
 "יצוא חקלאי ~$2.4B/שנה (תמרים #1 עולמי, פלפל, אבוקדו, עגבניות שרי, פרחים, עשבי תיבול, הדרים; שוק עיקרי EU). יבוא ~$6.1B (חיטה, תירס, סויה, בשר, קפה). מאזן שלילי ~$3.7B.\n"
 "== עובדות מפתח ==\n"
 "ישראל מובילה עולמית בהשקיה בטפטוף ובחקלאות מדבר. ~700 חברות אגריפוד-טק פעילות. אופקים והנגב = לב מתפתח של חדשנות חקלאית.")
# ---- live data injection: real-time snapshot fed into every AgroMind answer ----
_LIVE_CACHE = {"t": 0, "txt": ""}
_LIVE_TTL = 300   # 5 min — avoid hammering Yahoo/Open-Meteo on every question
_LIVE_STOCKS = [
    ("ICL", "כיל · דשנים"), ("EVGN", "אבוג׳ן · גנומיקה"), ("000553.SZ", "אדמה · הגנת הצומח"),
    ("GILT", "גילת"), ("DE", "John Deere · מיכון"), ("CTVA", "Corteva · זרעים"),
    ("NTR", "Nutrien · דשנים"), ("ZW=F", "חיטה CBOT"), ("ZC=F", "תירס CBOT"),
]
def live_snapshot():
    import time as _t
    now = _t.time()
    if _LIVE_CACHE["txt"] and now - _LIVE_CACHE["t"] < _LIVE_TTL:
        return _LIVE_CACHE["txt"]
    lines = []
    # live market prices
    try:
        rows = []
        for sym, name in _LIVE_STOCKS:
            try:
                d = fetch_symbol(sym)
                if d and d.get("price") is not None:
                    p, pv = d["price"], d.get("prev")
                    ch = ("%+.1f%%" % ((p - pv) / pv * 100)) if pv else ""
                    rows.append("  %s (%s): %s %s %s" % (name, sym, round(p, 2), d.get("currency", ""), ch))
            except Exception:
                pass
        if rows:
            lines.append("מחירים חיים (Yahoo, מתעדכן):\n" + "\n".join(rows))
    except Exception:
        pass
    # live weather / field — Ofakim
    try:
        w = fetch_weather(31.31, 34.62)
        c = (w or {}).get("current", {})
        if c:
            sm = c.get("soil_moisture_0_to_1cm")
            lines.append("מזג אוויר וקרקע · אופקים כעת (Open-Meteo): טמפ׳ אוויר %s°C, לחות %s%%, טמפ׳ קרקע %s°C, לחות קרקע %s, רוח %s קמ״ש, משקעים %s מ״מ."
                         % (c.get("temperature_2m", "—"), c.get("relative_humidity_2m", "—"),
                            c.get("soil_temperature_0cm", "—"),
                            (str(round(sm*100)) + "%") if isinstance(sm, (int, float)) else "—",
                            c.get("wind_speed_10m", "—"), c.get("precipitation", "—")))
    except Exception:
        pass
    txt = ("\n\n=== נתונים חיים (בזמן אמת, מהאתר) ===\n" + "\n".join(lines)) if lines else ""
    _LIVE_CACHE["t"] = now; _LIVE_CACHE["txt"] = txt
    return txt

def build_prompt(q):
    return ("אתה AgroMind, מנוע הידע של זירת האגרו-טק AgroData. ענה בעברית תשובה מלאה, מפורטת ומובנית (פתיח קצר ואז נקודות/פסקאות). "
            "בסס את התשובה בעיקר על מאגר הזירה והנתונים החיים שלהלן, והוסף ידע מקצועי עדכני היכן שרלוונטי. כשהשאלה נוגעת למחירים, שוק, מזג אוויר או מצב השדה — השתמש בנתונים החיים וצטט אותם במפורש. אל תפתח את התשובה במילים ׳כ-AgroMind׳ — ענה ישירות לעניין. ציין חברות, מוסדות ונתונים ספציפיים. אל תמציא.\n\n=== מאגר הזירה ===\n" + KB + live_snapshot() + "\n\n=== שאלת המשתמש ===\n" + q)

ANTHROPIC_KEY   = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")
def ask_claude(q, history=None):
    if not ANTHROPIC_KEY:
        return {"answer": "מנוע Claude אינו מחובר. הגדר ANTHROPIC_API_KEY והפעל מחדש.", "demo": True}
    # Follow-up support: prior turns come as [{role:'user'|'assistant', content:'...'}].
    # Only the FIRST user turn gets the grounded build_prompt() wrapper; follow-ups are raw.
    msgs = []
    if history:
        for m in history[-8:]:
            role = "assistant" if m.get("role") == "assistant" else "user"
            content = str(m.get("content") or "").strip()
            if content:
                msgs.append({"role": role, "content": content})
    if msgs:
        msgs.append({"role": "user", "content": q})           # follow-up: keep context, don't re-wrap
    else:
        msgs = [{"role": "user", "content": build_prompt(q)}]  # first turn: grounded prompt
    body = json.dumps({"model": ANTHROPIC_MODEL, "max_tokens": 1600,
                       "messages": msgs}).encode("utf-8")
    last = ""
    for attempt in range(3):
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body,
                                     headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        try:
            d = json.load(urllib.request.urlopen(req, timeout=120))
            txt = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text").strip()
            return {"answer": txt or "—", "demo": False, "model": ANTHROPIC_MODEL, "engine": "claude"}
        except Exception as e:
            code = getattr(e, "code", None)
            last = str(code) if code else type(e).__name__
            if code in (401, 403):
                break                                  # bad key/permission — retrying won't help
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))        # transient (429/5xx/timeout) — back off and retry
    # Claude failed (bad key/model/credits) → graceful fallback to Gemini so AgroMind still answers
    try:
        gq = q
        if history:
            ctx = "\n".join((("משתמש: " if m.get("role") != "assistant" else "AgroMind: ") + str(m.get("content") or "")) for m in history[-6:])
            gq = "המשך שיחה. ההקשר עד כה:\n" + ctx + "\n\nשאלה: " + q
        g = ask_gemini(gq)
        if g and not g.get("demo"):
            g["fallback"] = "claude->gemini"
            return g
    except Exception:
        pass
    return {"answer": "שגיאת חיבור ל-Claude (" + last + "). ודא שהמפתח תקין ושיש קרדיטים.", "demo": True}

def ask_gemini(q):
    if not GEMINI_KEY:
        return {"answer": "מנוע ה-AI עדיין לא מחובר. הגדר משתנה סביבה GEMINI_API_KEY והפעל מחדש את השרת.", "demo": True}
    prompt = build_prompt(q)
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + GEMINI_MODEL + ":generateContent?key=" + GEMINI_KEY
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.4, "maxOutputTokens": 2048, "thinkingConfig": {"thinkingBudget": 0}}}).encode("utf-8")
    code = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            d = json.load(urllib.request.urlopen(req, timeout=30))
            txt = d["candidates"][0]["content"]["parts"][0]["text"]
            return {"answer": txt.strip(), "demo": False, "model": GEMINI_MODEL, "engine": "gemini"}
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (401, 403):
                break                                  # bad key/permission — retrying won't help
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))        # transient (429/5xx/timeout) — back off and retry
    if code == 429:
        msg = "מנוע ה-AI זמנית אינו זמין (המכסה נגמרה או שאין דרגה חינמית לפרויקט). לחיבור מלא נדרש מפתח Gemini עם חשבון חיוב פעיל."
    elif code in (401, 403):
        msg = "בעיית הרשאה — ודא שמפתח ה-Gemini תקין ושה-Generative Language API מופעל בפרויקט."
    else:
        msg = "שגיאת חיבור זמנית למנוע ה-AI. נסו שוב בעוד רגע."
    return {"answer": msg, "demo": True, "err": code}

# --- auto-translation via Gemini (cached) ---
# ---- subscribers — real persistent records (details + plan) for traffic/valuation ----
SUBS_FILE = os.path.join(DATA_DIR, "subscribers.json")
SUBS_KEY = os.environ.get("SUBS_KEY", "ofakim2040")   # guard for viewing/exporting personal data
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "725869581208-lht6fbt3n4c43tpquucpcbbsbfd8l9cb.apps.googleusercontent.com")
ADMIN_EMAILS = set(e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "krispelitzik@gmail.com").split(",") if e.strip())
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "ofakim-agro-2026")   # server-side admin gate — SET THIS on the host
_ADMIN_TOKENS = {}          # session token -> expiry epoch (in-memory; cleared on restart)
_ADMIN_TTL = 60 * 24 * 3600   # 60 days
def _admin_secret():
    import hashlib
    return hashlib.sha256(("agro-admin::" + (ADMIN_PASSWORD or "agro")).encode()).digest()
def _new_admin_token():
    # stateless HMAC token — survives server restarts/redeploys (no in-memory store)
    import time as _t, hmac, hashlib
    exp = str(int(_t.time() + _ADMIN_TTL))
    sig = hmac.new(_admin_secret(), exp.encode(), hashlib.sha256).hexdigest()[:32]
    return exp + "." + sig
def _admin_token_valid(t):
    import time as _t, hmac, hashlib
    if not t: return False
    try:
        exp, sig = str(t).split(".", 1)
        if int(exp) < _t.time(): return False
        good = hmac.new(_admin_secret(), exp.encode(), hashlib.sha256).hexdigest()[:32]
        return hmac.compare_digest(sig, good)
    except Exception:
        return False
# ---- multi-admin team accounts (real logins beyond the single owner password) ----
ADMINS_FILE = os.path.join(DATA_DIR, "admins.json")
_ADMINS_LOCK = threading.Lock()
OWNER_NAME = os.environ.get("OWNER_NAME", "Itzik Krispel")
OWNER_USER = os.environ.get("OWNER_USER", "ofakim")
def _hash_pw(p):
    import hashlib
    return hashlib.sha256(("agro-pw::" + str(p)).encode()).hexdigest()
def _load_admins():
    try:
        with open(ADMINS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, list) else []
    except Exception:
        return []
_ADMINS = _load_admins()
def _save_admins():
    try:
        with open(ADMINS_FILE, "w", encoding="utf-8") as f:
            json.dump(_ADMINS, f, ensure_ascii=False)
    except Exception as e:
        print("save admins fail:", e)
def _find_admin(username, password):
    u = str(username or "").strip().lower()
    ph = _hash_pw(password)
    for a in _ADMINS:
        if a.get("username", "").lower() == u and a.get("pw") == ph:
            return a
    return None

_SUBS_LOCK = threading.Lock()
def _load_subs():
    try:
        with open(SUBS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, list) else []   # migrate old {regular,premium} -> fresh list
    except Exception:
        return []
_SUBS = _load_subs()   # list of {id, ts, provider, name, email, org, field, plan}
def _save_subs():
    try:
        with open(SUBS_FILE, "w", encoding="utf-8") as f:
            json.dump(_SUBS, f, ensure_ascii=False)
    except Exception as e:
        print("save subs fail:", e)
def _subs_counts():   # admins are excluded from customer counts
    reg = prem = 0
    for r in _SUBS:
        if r.get("role") == "admin": continue
        if r.get("plan") == "premium": prem += 1
        else: reg += 1
    return reg, prem

# ---- per-subscriber research workspace (datasets + saved research projects) ----
USERDATA_FILE = os.path.join(DATA_DIR, "userdata.json")
_UD_LOCK = threading.Lock()
def _load_userdata():
    try:
        with open(USERDATA_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}
_USERDATA = _load_userdata()   # { subId: {"datasets":[...], "projects":[...]} }
def _save_userdata():
    try:
        with open(USERDATA_FILE, "w", encoding="utf-8") as f:
            json.dump(_USERDATA, f, ensure_ascii=False)
    except Exception as e:
        print("save userdata fail:", e)
def _ud_bucket(uid):
    b = _USERDATA.get(uid)
    if not isinstance(b, dict):
        b = {"datasets": [], "projects": [], "history": []}; _USERDATA[uid] = b
    b.setdefault("datasets", []); b.setdefault("projects", []); b.setdefault("history", [])
    return b

def _log_history(uid, kind, title, q, a, page=""):
    """Append an AI query / research the user did, to their personal history (NotebookLM-style)."""
    if not uid:
        return
    try:
        with _UD_LOCK:
            b = _ud_bucket(uid)
            b["history"].insert(0, {
                "kind": kind or "query",
                "title": (title or q or "")[:180],
                "q": (q or "")[:2000],
                "a": (a or "")[:6000],
                "page": page or "",
                "ts": il_now().strftime("%Y-%m-%d %H:%M"),
            })
            del b["history"][300:]   # cap
            _save_userdata()
    except Exception as e:
        print("log history fail:", e)

_TR_LANGS = {"en":"English","de":"German","fr":"French","zh":"Simplified Chinese","ar":"Arabic","hi":"Hindi","ru":"Russian","es":"Spanish","pt":"Portuguese"}
_TR_CACHE = {}   # (lang, text) -> translation, in-memory

def translate_batch(texts, lang):
    langname = _TR_LANGS.get(lang)
    out = {}
    if not langname or not GEMINI_KEY:
        return {t: t for t in texts}
    todo = []
    for t in texts:
        c = _TR_CACHE.get((lang, t))
        if c is not None: out[t] = c
        elif t.strip(): todo.append(t)
        else: out[t] = t
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + GEMINI_MODEL + ":generateContent?key=" + GEMINI_KEY
    CH = 40
    for i in range(0, len(todo), CH):
        chunk = todo[i:i+CH]
        prompt = ("Translate each string in this JSON array from Hebrew to " + langname +
                  ". Keep brand names and acronyms as-is (AgroData, AgroBank, POC, SDG, NDVI, FAO, AI, IoT, GIS, World Bank, etc.). "
                  "Return ONLY a JSON array of the translated strings, same length and same order, nothing else.\n" +
                  json.dumps(chunk, ensure_ascii=False))
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                           "generationConfig": {"temperature": 0.2, "maxOutputTokens": 4096, "thinkingConfig": {"thinkingBudget": 0}}}).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            d = json.load(urllib.request.urlopen(req, timeout=45))
            txt = d["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt).strip()
            arr = json.loads(txt)
            for src, tr in zip(chunk, arr):
                if isinstance(tr, str) and tr.strip():
                    _TR_CACHE[(lang, src)] = tr; out[src] = tr
                else:
                    out[src] = src
        except Exception as e:
            print("translate_batch fail:", e)
            for src in chunk: out[src] = src
    return out

def translate_to_hebrew(texts):
    """Translate arbitrary (usually English) strings INTO Hebrew — for research titles etc."""
    out = {}
    if not GEMINI_KEY:
        return {t: t for t in texts}
    todo = []
    for t in texts:
        c = _TR_CACHE.get(("=>he", t))
        if c is not None: out[t] = c
        elif t.strip(): todo.append(t)
        else: out[t] = t
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + GEMINI_MODEL + ":generateContent?key=" + GEMINI_KEY
    CH = 20
    for i in range(0, len(todo), CH):
        chunk = todo[i:i+CH]
        prompt = ("Translate each string in this JSON array into Hebrew (the source is usually English academic titles). "
                  "Keep brand names, acronyms and scientific units as-is (NDVI, FAO, SDG, DNA, CO2, AI, IoT, GIS, pH, etc.). "
                  "Return ONLY a JSON array of the Hebrew strings, same length and same order, nothing else.\n" +
                  json.dumps(chunk, ensure_ascii=False))
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                           "generationConfig": {"temperature": 0.2, "maxOutputTokens": 4096, "thinkingConfig": {"thinkingBudget": 0}}}).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            d = json.load(urllib.request.urlopen(req, timeout=45))
            txt = d["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt).strip()
            arr = json.loads(txt)
            for src, tr in zip(chunk, arr):
                if isinstance(tr, str) and tr.strip():
                    _TR_CACHE[("=>he", src)] = tr; out[src] = tr
                else:
                    out[src] = src
        except Exception as e:
            print("translate_to_hebrew fail:", e)
            for src in chunk: out[src] = src
    return out

def ask_gemini_media(q, media):
    """מולטימודאל — Gemini רואה תמונות/איורים/תרשימים/וידאו. q הוא ההנחיה המלאה (בלי עטיפת מערכת)."""
    if not GEMINI_KEY:
        return {"answer": "מנוע ה-AI אינו מחובר.", "demo": True}
    parts = [{"text": q}]
    for m in (media or [])[:6]:
        data = m.get("data", "")
        if not data:
            continue
        parts.append({"inline_data": {"mime_type": m.get("mime", "image/png"), "data": data}})
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + GEMINI_MODEL + ":generateContent?key=" + GEMINI_KEY
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1024, "thinkingConfig": {"thinkingBudget": 0}}}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=120))
        txt = d["candidates"][0]["content"]["parts"][0]["text"]
        return {"answer": txt.strip(), "demo": False}
    except Exception as e:
        return {"answer": "שגיאה בניתוח המדיה.", "demo": True, "err": getattr(e, "code", None)}

def extract_spreadsheet(b64, mime="", name=""):
    """מחלץ טקסט מקובץ CSV או XLSX (ספריות סטנדרט בלבד)."""
    import io, zipfile
    import xml.etree.ElementTree as ET
    try:
        raw = base64.b64decode(b64)
    except Exception:
        return ""
    lname = (name or "").lower()
    if lname.endswith(".csv") or (mime and "csv" in mime):
        try:
            return raw.decode("utf-8", "ignore")[:6000]
        except Exception:
            return raw.decode("latin-1", "ignore")[:6000]
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            r = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in r.findall(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        out = []
        sheets = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        for sh in sheets[:3]:
            r = ET.fromstring(z.read(sh))
            for row in r.iter(ns + "row"):
                cells = []
                for c in row.findall(ns + "c"):
                    t = c.get("t"); v = c.find(ns + "v"); val = ""
                    if v is not None and v.text is not None:
                        if t == "s":
                            try: val = shared[int(v.text)]
                            except Exception: val = v.text
                        else:
                            val = v.text
                    else:
                        istag = c.find(ns + "is")
                        if istag is not None:
                            val = "".join(tt.text or "" for tt in istag.iter(ns + "t"))
                    cells.append(val or "")
                if any(cells):
                    out.append("\t".join(cells))
        return "\n".join(out)[:6000]
    except Exception:
        return ""

NEWSCACHE = {}
NEWSGOOD = {}   # last successful (non-empty) result per key — fallback when source hiccups
def fetch_news(q, region):
    q = (q or 'agritech OR agtech OR "agriculture technology" OR "food tech"').strip()
    key = region + "|" + q
    now = time.time()
    if key in NEWSCACHE and now - NEWSCACHE[key][0] < 300:   # 5-min cache
        return NEWSCACHE[key][1]
    if region == "il":
        url = "https://news.google.com/rss/search?q=%s&hl=iw-IL&gl=IL&ceid=IL:iw"
    else:
        url = "https://news.google.com/rss/search?q=%s&hl=en-US&gl=US&ceid=US:en"
    url = url % urllib.parse.quote(q)
    out = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; AgroDataBot/1.0)"})
        raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        for it in re.findall(r"<item>(.*?)</item>", raw, re.S)[:100]:
            def g(tag):
                m = re.search(r"<" + tag + r"[^>]*>(.*?)</" + tag + r">", it, re.S)
                return (m.group(1).strip() if m else "")
            title = re.sub(r"^<!\[CDATA\[|\]\]>$", "", g("title"))
            link = g("link"); pub = g("pubDate")
            ms = re.search(r'<source[^>]*url="([^"]*)"[^>]*>(.*?)</source>', it, re.S)
            surl = ms.group(1) if ms else ""
            src = ms.group(2).strip() if ms else ""
            host = urllib.parse.urlparse(surl).netloc.lower()
            if region == "il":
                if not host.endswith(".il"):
                    continue   # Israel feed = Israeli sources only
            else:
                # World feed = real press only — drop PR / press-release wires & junk
                BADSRC = ("einpresswire", "globenewswire", "prnewswire", "businesswire", "accesswire",
                          "stocktitan", "benzinga", "marketscreener", "streetinsider", "prweb", "openpr",
                          "digitaljournal", "manilatimes", "finanznachrichten", "prlog", "issuewire", "newsfilecorp")
                if any(b in host for b in BADSRC):
                    continue
            if src and title.endswith(" - " + src):
                title = title[:-(len(src) + 3)]
            title = title.replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"')
            if title and link:
                out.append({"title": title, "link": link, "source": src, "date": pub})
    except Exception:
        pass
    if out:
        res = {"items": out}
        NEWSCACHE[key] = (now, res)
        NEWSGOOD[key] = res          # remember last good feed
        return res
    # source returned empty / errored — serve the last successful feed if we have one
    if key in NEWSGOOD:
        return NEWSGOOD[key]
    return {"items": []}             # nothing cached yet — don't store empty, retry next call

def fetch_research(q, frm, scope="il"):
    frm = re.sub(r"[^0-9\-]", "", frm or "")[:10] or "2021-01-01"
    inst_f = "" if scope == "world" else "institutions.country_code:IL,"
    base = ("https://api.openalex.org/works?filter=" + inst_f +
            "concepts.id:C118518473,from_publication_date:" + frm +
            "&sort=publication_date:desc&per-page=30&mailto=krispelitzik@gmail.com")
    if q and q.strip():
        base += "&search=" + urllib.parse.quote(q.strip())
    try:
        req = urllib.request.Request(base, headers={"User-Agent": "AgroData/1.0 (mailto:krispelitzik@gmail.com)"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
        out = []
        for w in d.get("results", []):
            title = w.get("title") or ""
            if not title:
                continue
            authors = ", ".join((a.get("author", {}) or {}).get("display_name", "") for a in (w.get("authorships") or [])[:3])
            inst = ""; country = ""
            for a in (w.get("authorships") or []):
                for it in (a.get("institutions") or []):
                    if scope == "world" or it.get("country_code") == "IL":
                        inst = it.get("display_name", ""); country = it.get("country_code", ""); break
                if inst:
                    break
            url = w.get("doi") or (w.get("primary_location", {}) or {}).get("landing_page_url") or w.get("id") or ""
            out.append({"title": title, "authors": authors, "year": w.get("publication_year"),
                        "date": w.get("publication_date", ""),
                        "inst": inst, "country": country, "type": w.get("type", ""), "url": url})
        return {"items": out, "count": d.get("meta", {}).get("count")}
    except Exception as e:
        return {"items": [], "err": str(getattr(e, "code", "") or type(e).__name__)}

def fetch_weather(lat, lon):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=" + str(lat) + "&longitude=" + str(lon) +
           "&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,soil_temperature_0cm,soil_moisture_0_to_1cm" +
           "&daily=temperature_2m_min,temperature_2m_max,precipitation_probability_max,wind_speed_10m_max&forecast_days=2&timezone=auto")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=15))
        return {"ok": True, "current": d.get("current", {}), "units": d.get("current_units", {}),
                "daily": d.get("daily", {})}
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__)}

# ---- AgroLake: central agricultural data repository (real open sources) ----
LAKECACHE = {}
WB = {  # World Bank indicators for Israel (ISR)
  "yield":  ("AG.YLD.CREL.KG",   "יבול דגנים",            "ק\"ג/הקטר",   "AG.YLD.CREL.KG"),
  "land":   ("AG.LND.AGRI.ZS",   "שטח חקלאי",             "% משטח הארץ", "AG.LND.AGRI.ZS"),
  "arable": ("AG.LND.ARBL.HA",   "אדמה בת-עיבוד",         "הקטר",        "AG.LND.ARBL.HA"),
  "water":  ("ER.H2O.FWAG.ZS",   "צריכת מים לחקלאות",     "% מכלל המים", "ER.H2O.FWAG.ZS"),
  "export": ("TX.VAL.FOOD.ZS.UN", "יצוא מזון",            "% מכלל היצוא", "TX.VAL.FOOD.ZS.UN"),
  "aqua":   ("ER.FSH.AQUA.MT",    "ייצור מדגה (חקלאות ימית)", "טון",     "ER.FSH.AQUA.MT"),
  "forest": ("AG.LND.FRST.ZS",    "שטח יער",               "% משטח הארץ", "AG.LND.FRST.ZS"),
  # SDG · food security & sustainability (World Bank, ISR)
  "foodprod":  ("AG.PRD.FOOD.XD",    "מדד ייצור מזון",        "אינדקס (2015=100)", "AG.PRD.FOOD.XD"),
  "cropprod":  ("AG.PRD.CROP.XD",    "מדד ייצור צומח",        "אינדקס (2015=100)", "AG.PRD.CROP.XD"),
  "lvskprod":  ("AG.PRD.LVSK.XD",    "מדד ייצור מהחי",        "אינדקס (2015=100)", "AG.PRD.LVSK.XD"),
  "undernour": ("SN.ITK.DEFC.ZS",    "תת-תזונה באוכלוסייה",   "% מהאוכלוסייה",      "SN.ITK.DEFC.ZS"),
  "foodinsec": ("SN.ITK.MSFI.ZS",    "חוסר-ביטחון תזונתי",    "% מהאוכלוסייה",      "SN.ITK.MSFI.ZS"),
  "foodimp":   ("TM.VAL.FOOD.ZS.UN", "יבוא מזון",             "% מכלל היבוא",       "TM.VAL.FOOD.ZS.UN"),
}
# World Bank indicators for other markets (country-specific)
WBC = {
  "br_yield": ("AG.YLD.CREL.KG", "BRA", "יבול דגנים · ברזיל",   "ק\"ג/הקטר"),
  "ar_yield": ("AG.YLD.CREL.KG", "ARG", "יבול דגנים · ארגנטינה", "ק\"ג/הקטר"),
  "ru_yield": ("AG.YLD.CREL.KG", "RUS", "יבול דגנים · רוסיה",    "ק\"ג/הקטר"),
  "cn_yield": ("AG.YLD.CREL.KG", "CHN", "יבול דגנים · סין",      "ק\"ג/הקטר"),
  "us_yield": ("AG.YLD.CREL.KG", "USA", "יבול דגנים · ארה\"ב",   "ק\"ג/הקטר"),
  "cn_land":  ("AG.LND.AGRI.ZS", "CHN", "שטח חקלאי · סין",       "% משטח"),
  "br_land":  ("AG.LND.AGRI.ZS", "BRA", "שטח חקלאי · ברזיל",     "% משטח"),
  # global aggregates (whole world) — FAO-sourced via World Bank
  "wld_yield": ("AG.YLD.CREL.KG", "WLD", "יבול דגנים · עולם",        "ק\"ג/הקטר"),
  "wld_land":  ("AG.LND.AGRI.ZS", "WLD", "שטח חקלאי · עולם",         "% משטח היבשה"),
  "wld_fert":  ("AG.CON.FERT.ZS", "WLD", "צריכת דשן · עולם",         "ק\"ג/הקטר"),
  "wld_water": ("ER.H2O.FWAG.ZS", "WLD", "צריכת מים לחקלאות · עולם", "% מכלל המים"),
  "wld_food":  ("AG.PRD.FOOD.XD", "WLD", "מדד ייצור מזון · עולם",    "אינדקס (2015=100)"),
}
def _wb(ind, country="ISR"):
    url = ("https://api.worldbank.org/v2/country/" + country + "/indicator/" + ind +
           "?format=json&per_page=80")
    req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0"})
    d = json.load(urllib.request.urlopen(req, timeout=20))
    rows = [(r.get("date"), r.get("value")) for r in (d[1] or []) if r.get("value") is not None]
    rows.sort(key=lambda x: x[0])
    return rows[-24:]
def _climate():
    end = datetime.date.today()
    start = end - datetime.timedelta(days=730)
    url = ("https://archive-api.open-meteo.com/v1/archive?latitude=31.31&longitude=34.62"
           "&start_date=" + start.isoformat() + "&end_date=" + end.isoformat() +
           "&daily=temperature_2m_mean,precipitation_sum&timezone=auto")
    req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0"})
    d = json.load(urllib.request.urlopen(req, timeout=25))
    dl = d.get("daily", {})
    dates = dl.get("time", []); temps = dl.get("temperature_2m_mean", []); prec = dl.get("precipitation_sum", [])
    mon = {}
    for i, dt in enumerate(dates):
        m = dt[:7]
        mon.setdefault(m, [[], 0.0])
        if temps[i] is not None: mon[m][0].append(temps[i])
        if prec[i] is not None: mon[m][1] += prec[i]
    labels = sorted(mon.keys())
    tavg = [round(sum(mon[m][0]) / len(mon[m][0]), 1) if mon[m][0] else None for m in labels]
    psum = [round(mon[m][1], 1) for m in labels]
    return labels, [{"name": "טמפ' ממוצעת (°C)", "data": tavg},
                    {"name": "משקעים (מ\"מ)", "data": psum, "unit": "מ\"מ"}]
# Eurostat (EU open statistics, JSON-stat, no key)
EU = {
  "eu_cereal": ("apro_cpsh1", {"crops": "C0000", "strucpro": "HPRD_HUMD_EU_THS_T", "geo": "EU27_2020"},
                "ייצור דגנים · האיחוד האירופי", "אלף טון"),
  "eu_area":   ("apro_cpsh1", {"crops": "C0000", "strucpro": "AR_THS_HA", "geo": "EU27_2020"},
                "שטח דגנים · האיחוד האירופי", "אלף הקטר"),
  "eu_organic": ("sdg_02_40", {"geo": "EU27_2020"},
                "חקלאות אורגנית · האיחוד האירופי", "% מהשטח החקלאי"),
}
def fetch_eurostat(code, params):
    url = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/" + code +
           "?format=JSON&" + urllib.parse.urlencode(params))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
    d = json.load(urllib.request.urlopen(req, timeout=25))
    ids = d["id"]; sizes = d["size"]
    strides = [1] * len(sizes)
    for i in range(len(sizes) - 2, -1, -1):
        strides[i] = strides[i + 1] * sizes[i + 1]
    tdim = ids.index("time")
    tcat = d["dimension"]["time"]["category"]["index"]
    years = sorted(tcat, key=lambda k: tcat[k])
    vals = d["value"]
    labels = []; series = []
    for y in years:
        pos = [0] * len(ids); pos[tdim] = tcat[y]
        idx = sum(pos[i] * strides[i] for i in range(len(ids)))
        v = vals.get(str(idx))
        if v is not None:
            labels.append(y); series.append(round(v, 2))
    return labels, series

def fetch_lake(ds):
    now = time.time()
    if ds in LAKECACHE and now - LAKECACHE[ds][0] < 3600:
        return LAKECACHE[ds][1]
    try:
        if ds == "climate":
            labels, series = _climate()
            out = {"ok": True, "id": ds, "title": "אקלים וקרקע · אופקים", "unit": "",
                   "source": "Open-Meteo (ERA5)", "source_url": "https://open-meteo.com/",
                   "note": "ממוצע חודשי · 24 חודשים אחרונים", "labels": labels, "series": series}
        elif ds in EU:
            code, params, title, unit = EU[ds]
            labels, vals = fetch_eurostat(code, params)
            out = {"ok": True, "id": ds, "title": title, "unit": unit,
                   "source": "Eurostat", "source_url": "https://ec.europa.eu/eurostat",
                   "note": "נתונים שנתיים · " + unit + " · EU27",
                   "labels": labels,
                   "series": [{"name": title + " (" + unit + ")", "data": vals, "unit": unit}]}
        elif ds in WBC:
            ind, cc, title, unit = WBC[ds]
            rows = _wb(ind, cc)
            out = {"ok": True, "id": ds, "title": title, "unit": unit,
                   "source": "World Bank Open Data", "source_url": "https://data.worldbank.org",
                   "note": "נתונים שנתיים · " + unit,
                   "labels": [r[0] for r in rows],
                   "series": [{"name": title + " (" + unit + ")",
                               "data": [round(r[1], 2) for r in rows], "unit": unit}]}
        elif ds in WB:
            ind, title, unit, _ = WB[ds]
            rows = _wb(ind)
            out = {"ok": True, "id": ds, "title": title + " · ישראל", "unit": unit,
                   "source": "World Bank Open Data", "source_url": "https://data.worldbank.org/country/israel",
                   "note": "נתונים שנתיים · " + unit,
                   "labels": [r[0] for r in rows],
                   "series": [{"name": title + " (" + unit + ")",
                               "data": [round(r[1], 2) for r in rows], "unit": unit}]}
        else:
            return {"ok": False, "err": "unknown dataset"}
        LAKECACHE[ds] = (now, out)
        return out
    except Exception as e:
        return {"ok": False, "id": ds, "err": str(getattr(e, "code", "") or type(e).__name__)}

# ---- country comparison: same World Bank indicator, Israel vs peers ----
CMPCACHE = {}
# label, country code, colour (Israel first / highlighted)
CMP_PEERS = [("ישראל", "ISR", "#1c6b45"), ("האיחוד האירופי", "EUU", "#2b8fb0"),
             ("עולם", "WLD", "#c79a2e"), ("ארה״ב", "USA", "#8a6d3b"),
             ("הולנד", "NLD", "#6a45c0"), ("ספרד", "ESP", "#c4562e")]
def fetch_compare(ds):
    now = time.time()
    if ds in CMPCACHE and now - CMPCACHE[ds][0] < 3600:
        return CMPCACHE[ds][1]
    if ds not in WB:
        return {"ok": False, "err": "unknown dataset"}
    ind, title, unit, _ = WB[ds]
    series = []
    latest = []   # [{name, cc, colour, value, year}] — for a map / ranked view
    labels_ref = []
    for name, cc, colour in CMP_PEERS:
        try:
            rows = _wb(ind, cc)
        except Exception:
            rows = []
        data = [round(r[1], 2) for r in rows]
        yrs = [r[0] for r in rows]
        if len(yrs) > len(labels_ref):
            labels_ref = yrs
        series.append({"name": name, "cc": cc, "colour": colour, "data": data})
        if rows:
            latest.append({"name": name, "cc": cc, "colour": colour,
                           "value": round(rows[-1][1], 2), "year": rows[-1][0]})
    out = {"ok": True, "id": ds, "title": title, "unit": unit,
           "source": "World Bank Open Data", "labels": labels_ref,
           "series": series, "latest": latest}
    CMPCACHE[ds] = (now, out)
    return out

# ---- data.gov.il — Israeli government open data (CKAN, no key) ----
GOVCACHE = {}
def fetch_govdata(q):
    q = (q or "חקלאות").strip()
    now = time.time()
    if q in GOVCACHE and now - GOVCACHE[q][0] < 900:   # 15-min cache
        return GOVCACHE[q][1]
    url = ("https://data.gov.il/api/3/action/package_search?rows=24&q=" +
           urllib.parse.quote(q))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
        res = d.get("result", {})
        out = []
        for x in res.get("results", []):
            org = (x.get("organization") or {}).get("title") or ""
            resfmts = sorted(set((r.get("format") or "").upper() for r in x.get("resources", []) if r.get("format")))
            out.append({
                "title": x.get("title") or x.get("name"),
                "org": org,
                "notes": (x.get("notes") or "").strip()[:220],
                "url": "https://data.gov.il/dataset/" + (x.get("name") or ""),
                "formats": resfmts,
                "resources": len(x.get("resources", [])),
                "updated": (x.get("metadata_modified") or "")[:10],
            })
        result = {"ok": True, "count": res.get("count", len(out)), "items": out}
        GOVCACHE[q] = (now, result)
        return result
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__), "items": []}

# ---- UN Comtrade — world trade flows (free preview, no key) ----
COMTRADE_PARTNERS = {}
TRADECACHE = {}
def _load_partners():
    if COMTRADE_PARTNERS:
        return COMTRADE_PARTNERS
    try:
        req = urllib.request.Request("https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json",
                                     headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=25))
        if isinstance(d, dict):
            d = d.get("results", [])
        for r in d:
            COMTRADE_PARTNERS[str(r.get("PartnerCode"))] = r.get("text") or r.get("PartnerDesc")
    except Exception:
        pass
    return COMTRADE_PARTNERS
def fetch_trade(cmd, flow, reporter="376", period="2023"):
    key = (cmd, flow, reporter, period)
    now = time.time()
    if key in TRADECACHE and now - TRADECACHE[key][0] < 3600:
        return TRADECACHE[key][1]
    url = ("https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode=" + reporter +
           "&period=" + period + "&cmdCode=" + cmd + "&flowCode=" + flow)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
        d = None
        for att in range(3):
            try:
                d = json.load(urllib.request.urlopen(req, timeout=25)); break
            except urllib.error.HTTPError as he:
                if he.code == 429 and att < 2:
                    time.sleep(2 + att * 2); continue
                raise
        names = _load_partners()
        rows = []
        for it in d.get("data", []):
            pc = str(it.get("partnerCode"))
            if pc == "0":            # skip World aggregate
                continue
            val = it.get("primaryValue")
            if not val:
                continue
            nm = names.get(pc, pc)
            if nm and ("nes" in nm or "not elsewhere" in nm.lower()):
                continue
            rows.append((nm, val))
        rows.sort(key=lambda x: x[1], reverse=True)
        rows = rows[:12]
        flowname = "יצוא" if flow == "X" else "יבוא"
        out = {"ok": True, "id": "trade", "title": flowname + " · " + period,
               "unit": "USD", "source": "UN Comtrade", "source_url": "https://comtrade.un.org",
               "note": "ערך סחר בדולרים · " + period + " · " + flowname + " (12 השותפים המובילים)",
               "labels": [r[0] for r in rows],
               "series": [{"name": "ערך סחר ($)", "data": [round(r[1]) for r in rows], "unit": "USD"}]}
        if not rows:
            out["ok"] = False; out["err"] = "no-data"
        TRADECACHE[key] = (now, out)
        return out
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__)}

# ---- AgroIndex: Israeli agri-tech ecosystem index, computed from our own data ----
AIDX_DEALS = [("IrriSense", 12, "השקיה ומים"), ("SkyAgro", 34, "רובוטיקה"), ("BeeHive Data", 8, "חישה ו-AI"),
              ("SoilX", 27, "חישה ו-AI"), ("FreshChain", 60, "פוד-טק"), ("AlgaeProtein", 15, "פוד-טק"),
              ("CropVision AI", 22, "חישה ו-AI"), ("VertiFarm", 18, "פוד-טק"), ("SeedGen", 48, "זרעים וגנטיקה"),
              ("AquaLoop", 9, "פוד-טק")]
AIDX_SECTORS = ["חישה ו-AI", "פוד-טק", "השקיה ומים", "רובוטיקה", "זרעים וגנטיקה", "ביו והגנת הצומח"]
AIDX_CAMPSEC = {"אנרגיה וסביבה": "ביו והגנת הצומח", "רחפנים ו-AI": "רובוטיקה", "פוד-טק": "פוד-טק",
                "רובוטיקה": "רובוטיקה", "השקיה ומים": "השקיה ומים", "חקלאות עירונית": "פוד-טק",
                "זרעים וגנטיקה": "זרעים וגנטיקה", "כללי": "ביו והגנת הצומח"}
def compute_agroindex():
    camps = load_campaigns() or []
    sec = {s: 0.0 for s in AIDX_SECTORS}
    deal_total = 0.0
    top = []
    for n, amt, s in AIDX_DEALS:
        v = amt * 1e6
        sec[s] += v; deal_total += v; top.append((n, s, v))
    camp_raised = 0; backers = 0
    for c in camps:
        r = int(c.get("raised", 0)); camp_raised += r; backers += int(c.get("backers", 0))
        cs = AIDX_CAMPSEC.get(c.get("cat"), "ביו והגנת הצומח")
        if cs in sec:
            sec[cs] += r
        top.append((c.get("title"), c.get("cat"), r))
    total = deal_total + camp_raised
    sectors = [{"name": s, "pct": (round(sec[s] / total * 100) if total else 0)} for s in AIDX_SECTORS]
    deals_count = len(AIDX_DEALS) + len(camps)
    idx = round(100 + deals_count * 2.2 + backers * 0.02 + camp_raised / 1e6 * 0.6 + deal_total / 1e6 * 0.12, 1)
    top.sort(key=lambda x: x[2], reverse=True)
    top = [{"name": t[0], "sector": t[1], "amount": t[2]} for t in top[:8]]
    return {"ok": True, "index": idx,
            "kpis": {"funding": total, "startups": 712, "deals": deals_count,
                     "backers": backers, "avg": (round(total / deals_count) if deals_count else 0)},
            "sectors": sectors, "top": top,
            "note": "מחושב חי מנתוני הזירה — AgroCapital + AgroInvest"}

# ---- data.gov.il datastore: Ministry of Agriculture pesticide registry (live rows) ----
PEST_RID = "cffe0c50-6856-4187-9315-51bc113cb718"   # מאגר חומרי הדברה · משרד החקלאות
PESTCACHE = {}
def fetch_pesticides(q, limit=25):
    q = (q or "").strip()
    key = (q, limit)
    now = time.time()
    if key in PESTCACHE and now - PESTCACHE[key][0] < 900:
        return PESTCACHE[key][1]
    url = ("https://data.gov.il/api/3/action/datastore_search?resource_id=" + PEST_RID +
           "&limit=" + str(limit) + ("&q=" + urllib.parse.quote(q) if q else ""))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=25))
        res = d.get("result", {})
        out = []
        for r in res.get("records", []):
            out.append({
                "name": r.get("שם תכשיר", ""), "name_en": r.get("שם תכשיר אנגלי", ""),
                "active": r.get("חומר פעיל", ""), "type": r.get("סוג פעילות", ""),
                "crop": r.get("גידול", ""), "pest": r.get("נגע", ""),
                "tox": r.get("רעילות", ""), "holder": r.get("בעל רשיון", ""),
                "dose": r.get("מינון ליישום", ""), "label": r.get("תווית", ""),
            })
        result = {"ok": True, "total": res.get("total", len(out)), "items": out}
        PESTCACHE[key] = (now, result)
        return result
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__), "items": []}

# ---- Medical cannabis registries (data.gov.il, live rows) ----
CANN = {
  "holders":    ("c05fc5e0-c292-4633-8b06-e4f8b635d2a0",
                 ["company_name", "type_description", "type", "notes"],
                 ["חברה / בעל רישיון", "סוג פעילות", "קטגוריה", "הערות"], "בעלי רישיון עיסוק בקנביס"),
  "pharmacies": ("f635f611-5b6d-4b21-9cd3-ce7b14da6c11",
                 ["pharmacy_name", "pharmacy_city", "pharmacy_street", "pharmacy_delivery"],
                 ["בית מרקחת", "עיר", "כתובת", "משלוח"], "בתי מרקחת מורשים לקנביס"),
  "doctors":    ("37f14c29-47af-4b6c-b38e-e08a15e15b5b",
                 ["dr_name", "specialty", "institution", "city"],
                 ["רופא/ה", "התמחות", "מוסד", "עיר"], "רופאים מוסמכים לרישיון קנביס"),
}
CANNCACHE = {}
def fetch_cannabis(ds, q, limit=40):
    if ds not in CANN:
        ds = "holders"
    rid, fields, labels, title = CANN[ds]
    key = (ds, q, limit)
    now = time.time()
    if key in CANNCACHE and now - CANNCACHE[key][0] < 900:
        return CANNCACHE[key][1]
    url = ("https://data.gov.il/api/3/action/datastore_search?resource_id=" + rid +
           "&limit=" + str(limit) + ("&q=" + urllib.parse.quote(q) if q else ""))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=25))
        res = d.get("result", {})
        rows = [[str(r.get(f, "") or "") for f in fields] for r in res.get("records", [])]
        out = {"ok": True, "title": title, "cols": labels, "total": res.get("total", len(rows)), "rows": rows}
        CANNCACHE[key] = (now, out)
        return out
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__), "rows": []}

# ---- AgroFlora: live plant identifier via iNaturalist (open, no key) ----
FLORACACHE = {}
def fetch_flora(q):
    q = (q or "").strip()
    if not q:
        return {"ok": True, "items": []}
    now = time.time()
    if q in FLORACACHE and now - FLORACACHE[q][0] < 900:
        return FLORACACHE[q][1]
    url = ("https://api.inaturalist.org/v1/taxa?iconic_taxa=Plantae&per_page=24&locale=he&q=" +
           urllib.parse.quote(q))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0 (krispelitzik@gmail.com)"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
        out = []
        for t in d.get("results", []):
            dp = t.get("default_photo") or {}
            out.append({
                "id": t.get("id"), "sci": t.get("name", ""),
                "he": t.get("preferred_common_name", ""),
                "rank": t.get("rank", ""), "obs": t.get("observations_count", 0),
                "photo": dp.get("medium_url") or dp.get("square_url") or "",
                "wiki": t.get("wikipedia_url") or "",
                "inat": "https://www.inaturalist.org/taxa/" + str(t.get("id", "")),
            })
        result = {"ok": True, "count": d.get("total_results", len(out)), "items": out}
        FLORACACHE[q] = (now, result)
        return result
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__), "items": []}

# ---- Israeli Companies Registrar (data.gov.il, live) — agri-tech company lookup ----
COMP_RID = "f004176c-b85f-4542-8901-7b3176f9a054"   # מאגר חברות · רשם החברות (728k)
COMPCACHE = {}
def fetch_companies(q, limit=30):
    q = (q or "חקלאות").strip()
    key = (q, limit)
    now = time.time()
    if key in COMPCACHE and now - COMPCACHE[key][0] < 900:
        return COMPCACHE[key][1]
    url = ("https://data.gov.il/api/3/action/datastore_search?resource_id=" + COMP_RID +
           "&limit=" + str(limit) + "&q=" + urllib.parse.quote(q))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=25))
        res = d.get("result", {})
        out = []
        for c in res.get("records", []):
            out.append({
                "num": c.get("מספר חברה", ""), "name": c.get("שם חברה", ""),
                "name_en": c.get("שם באנגלית", ""), "type": c.get("סוג תאגיד", ""),
                "status": c.get("סטטוס חברה", ""), "purpose": (c.get("מטרת החברה") or "").strip(),
                "founded": (c.get("תאריך התאגדות") or "")[:10],
                "gov": c.get("חברה ממשלתית", ""),
            })
        result = {"ok": True, "total": res.get("total", len(out)), "items": out}
        COMPCACHE[key] = (now, result)
        return result
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__), "items": []}

APPSTORE_CACHE = {}
def fetch_appstore(term, country="us", limit=40):
    term = (term or "agriculture").strip()
    key = (term, country, limit)
    now = time.time()
    if key in APPSTORE_CACHE and now - APPSTORE_CACHE[key][0] < 3600:
        return APPSTORE_CACHE[key][1]
    url = ("https://itunes.apple.com/search?term=" + urllib.parse.quote(term) +
           "&entity=software&limit=" + str(limit) + "&country=" + country)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        return {"ok": False, "items": [], "err": str(e)[:60]}
    items = []
    for a in d.get("results", []):
        items.append({
            "name": a.get("trackName"),
            "dev": a.get("artistName"),
            "rating": round(a.get("averageUserRating") or 0, 2),
            "reviews": a.get("userRatingCount") or 0,
            "genre": a.get("primaryGenreName"),
            "icon": a.get("artworkUrl100") or a.get("artworkUrl60"),
            "url": a.get("trackViewUrl"),
            "desc": (a.get("description") or "").replace("\n", " ")[:220],
            "price": a.get("formattedPrice") or "חינם",
        })
    out = {"ok": True, "count": d.get("resultCount", len(items)), "items": items}
    APPSTORE_CACHE[key] = (now, out)
    return out

BOOKS_CACHE = {}
GBOOKS_KEY = os.environ.get("GOOGLE_BOOKS_API_KEY", "")
def fetch_gbooks(q, num=30, lang="heb"):
    q = (q or "agriculture").strip()
    ck = ("gb", q, num, lang); now = time.time()
    if ck in BOOKS_CACHE and now - BOOKS_CACHE[ck][0] < 3600:
        return BOOKS_CACHE[ck][1]
    url = ("https://www.googleapis.com/books/v1/volumes?q=" + urllib.parse.quote(q) +
           "&langRestrict=" + lang + "&maxResults=" + str(min(40, num)) +
           "&orderBy=relevance&country=IL&key=" + GBOOKS_KEY)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        return {"ok": False, "items": [], "err": str(e)[:80]}
    items = []
    for it in d.get("items", []):
        v = it.get("volumeInfo", {}) or {}
        a = it.get("accessInfo", {}) or {}
        img = (v.get("imageLinks") or {})
        cover = img.get("thumbnail") or img.get("smallThumbnail") or ""
        if cover.startswith("http://"):
            cover = "https://" + cover[7:]
        readable = a.get("viewability") in ("ALL_PAGES",) or (a.get("pdf", {}) or {}).get("isAvailable") or (a.get("epub", {}) or {}).get("isAvailable")
        items.append({
            "title": v.get("title", ""),
            "author": (v.get("authors") or [""])[0],
            "year": (v.get("publishedDate") or "")[:4],
            "editions": 0,
            "cover": cover,
            "scanned": bool(readable),
            "desc": (v.get("description") or (it.get("searchInfo", {}) or {}).get("textSnippet") or "")[:220],
            "subjects": [s for s in (v.get("categories") or [])[:3] if s],
            "read": a.get("webReaderLink") or v.get("infoLink") or v.get("previewLink") or "",
        })
    out = {"ok": True, "total": d.get("totalItems", len(items)), "items": items, "src": "gbooks"}
    BOOKS_CACHE[ck] = (now, out)
    return out

def fetch_books(q, num=30, lang=""):
    q = (q or "agriculture").strip()
    # עברית: Google Books נותן כיסוי עשיר בהרבה (אם יש מפתח)
    if lang == "heb" and GBOOKS_KEY:
        g = fetch_gbooks(q, num, "heb")
        if g.get("ok"):
            return g   # מחזיר גם אם ריק — לא ליפול ל-Open Library שיציג ספרים אנגליים
    if lang in ("heb", "eng"):
        q = q + " language:" + lang
    key = (q, num); now = time.time()
    if key in BOOKS_CACHE and now - BOOKS_CACHE[key][0] < 3600:
        return BOOKS_CACHE[key][1]
    url = ("https://openlibrary.org/search.json?q=" + urllib.parse.quote(q) +
           "&limit=" + str(num) + "&fields=title,author_name,first_publish_year,cover_i,ia,key,edition_count,first_sentence,subject")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        return {"ok": False, "items": [], "err": str(e)[:60]}
    items = []
    for b in d.get("docs", []):
        ia = b.get("ia") or []
        cover = b.get("cover_i")
        items.append({
            "title": b.get("title", ""),
            "author": (b.get("author_name") or [""])[0],
            "year": b.get("first_publish_year") or "",
            "editions": b.get("edition_count") or 0,
            "cover": ("https://covers.openlibrary.org/b/id/" + str(cover) + "-M.jpg") if cover else "",
            "scanned": bool(ia),
            "desc": ((b.get("first_sentence") or [""])[0] or "")[:200],
            "subjects": [s for s in (b.get("subject") or [])[:3] if s],
            "read": ("https://archive.org/details/" + ia[0]) if ia else ("https://openlibrary.org" + (b.get("key") or "")),
        })
    out = {"ok": True, "total": d.get("numFound", len(items)), "items": items}
    BOOKS_CACHE[key] = (now, out)
    return out

PAT_CACHE = {}
def fetch_patents(q, num=30):
    q = (q or "agriculture").strip()
    key = (q, num); now = time.time()
    if key in PAT_CACHE and now - PAT_CACHE[key][0] < 3600:
        return PAT_CACHE[key][1]
    inner = "q=" + q + "&type=PATENT&num=" + str(num)
    url = "https://patents.google.com/xhr/query?url=" + urllib.parse.quote(inner) + "&exp="
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        return {"ok": False, "items": [], "err": str(e)[:60]}
    def strip(s): return re.sub(r"<[^>]+>", "", s or "").strip()
    cl = d.get("results", {}).get("cluster", [])
    res = cl[0].get("result", []) if cl else []
    items = []
    for r in res:
        p = r.get("patent", {})
        pn = p.get("publication_number", "")
        items.append({
            "num": pn, "title": strip(p.get("title", "")),
            "assignee": strip(p.get("assignee", "")), "inventor": strip(p.get("inventor", "")),
            "date": p.get("priority_date", "") or p.get("publication_date", "") or p.get("grant_date", ""),
            "country": pn[:2] if pn else "",
            "abstract": strip(p.get("snippet", ""))[:240],
            "url": ("https://patents.google.com/patent/" + pn) if pn else "https://patents.google.com/",
        })
    out = {"ok": True, "total": d.get("results", {}).get("total_num_results", len(items)), "items": items}
    PAT_CACHE[key] = (now, out)
    return out

GPLAY_CACHE = {}
def _gplay_app(aid):
    u = "https://play.google.com/store/apps/details?id=" + aid + "&hl=en&gl=us"
    try:
        d = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=15).read().decode("utf-8", "ignore")
    except Exception:
        return None
    t = re.search(r'<meta property="og:title" content="([^"]+)"', d)
    img = re.search(r'<meta property="og:image" content="([^"]+)"', d)
    desc = re.search(r'<meta property="og:description" content="([^"]+)"', d)
    star = re.search(r'"ratingValue":"?([0-9.]+)', d) or re.search(r'([0-9]\.[0-9])\s*star', d)
    revs = re.search(r'"ratingCount":"?([0-9]+)', d)
    name = ((t.group(1) if t else "") or "").replace(" - Apps on Google Play", "").strip()
    if not name:
        return None
    return {"name": name, "rating": round(float(star.group(1)), 2) if star else 0,
            "reviews": int(revs.group(1)) if revs else 0,
            "icon": img.group(1) if img else "", "desc": (desc.group(1) if desc else "").replace("\n", " ")[:200],
            "url": u.split("&hl=")[0], "dev": ""}
def fetch_googleplay(term, limit=15):
    term = (term or "agriculture").strip(); key = (term, limit); now = time.time()
    if key in GPLAY_CACHE and now - GPLAY_CACHE[key][0] < 3600:
        return GPLAY_CACHE[key][1]
    try:
        s = urllib.request.urlopen(urllib.request.Request(
            "https://play.google.com/store/search?q=" + urllib.parse.quote(term) + "&c=apps&hl=en&gl=us",
            headers={"User-Agent": "Mozilla/5.0"}), timeout=20).read().decode("utf-8", "ignore")
    except Exception as e:
        return {"ok": False, "items": [], "err": str(e)[:60]}
    ids = []
    for m in re.findall(r'/store/apps/details\?id=([a-zA-Z0-9._]+)', s):
        if m not in ids:
            ids.append(m)
    ids = ids[:limit]
    items = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for r in ex.map(_gplay_app, ids):
            if r:
                items.append(r)
    out = {"ok": True, "count": len(items), "items": items}
    GPLAY_CACHE[key] = (now, out)
    return out

COMP_KEYWORDS = ["חקלאות", "אגרו", "השקיה", "זרעים", "חממות", "דשן", "מדגה", "פוד טק"]
COMPSTATS = {}
def _comp_count(q):
    url = ("https://data.gov.il/api/3/action/datastore_search?resource_id=" + COMP_RID +
           "&limit=0" + ("&q=" + urllib.parse.quote(q) if q else ""))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AgroData/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=20)).get("result", {}).get("total", 0)
def fetch_company_stats():
    now = time.time()
    if "s" in COMPSTATS and now - COMPSTATS["s"][0] < 21600:   # 6h cache
        return COMPSTATS["s"][1]
    try:
        stats = []
        counts = {}
        ths = []
        def work(kw): counts[kw] = _comp_count(kw)
        for kw in COMP_KEYWORDS + [""]:
            t = threading.Thread(target=work, args=(kw,)); t.start(); ths.append(t)
        for t in ths: t.join()
        for kw in COMP_KEYWORDS:
            stats.append({"term": kw, "count": counts.get(kw, 0)})
        out = {"ok": True, "total": counts.get("", 0), "stats": stats}
        COMPSTATS["s"] = (now, out)
        return out
    except Exception as e:
        return {"ok": False, "err": str(getattr(e, "code", "") or type(e).__name__), "stats": []}

def scan_sitemap():
    pages = []
    try:
        for f in sorted(os.listdir(WEB)):
            if f.endswith(".html"):
                title = f
                try:
                    raw = open(os.path.join(WEB, f), encoding="utf-8").read(8000)
                    m = re.search(r"<title[^>]*>([^<]+)</title>", raw, re.I)
                    if m:
                        title = re.sub(r"\s*·\s*AgroData.*$", "", m.group(1).strip()) or m.group(1).strip()
                except Exception:
                    pass
                pages.append({"file": f, "title": title})
    except Exception:
        pass
    apis = []
    try:
        src = open(os.path.join(HERE, "agro-proxy.py"), encoding="utf-8").read()
        apis = sorted(set(re.findall(r"/api/[a-z]+", src)))
    except Exception:
        pass
    return {"pages": pages, "apis": apis, "count": len(pages)}

def fetch_journal(issn):
    issn = re.sub(r"[^0-9Xx\-]", "", issn or "")[:9]
    if not issn:
        return {"items": []}
    url = ("https://api.crossref.org/journals/" + issn +
           "/works?rows=6&sort=published&order=desc"
           "&select=title,author,URL,DOI,published")
    req = urllib.request.Request(url, headers={"User-Agent": "AgroData/1.0 (mailto:krispelitzik@gmail.com)"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=20))
        out = []
        for it in d.get("message", {}).get("items", []):
            title = (it.get("title") or [""])[0]
            if not title:
                continue
            authors = ", ".join((a.get("family") or a.get("name") or "") for a in (it.get("author") or [])[:3])
            parts = ((it.get("published") or {}).get("date-parts") or [[None]])[0]
            year = parts[0] if parts else None
            link = it.get("URL") or (("https://doi.org/" + it["DOI"]) if it.get("DOI") else "")
            out.append({"title": title, "authors": authors, "year": year, "url": link})
        return {"items": out}
    except Exception as e:
        return {"items": [], "err": str(getattr(e, "code", "") or type(e).__name__)}

class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=WEB, **k)
    def log_message(self, *a): pass
    def end_headers(self):
        p = self.path.split("?")[0]
        if p.endswith(".html") or p.endswith("/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()
    def do_GET(self):
        if self.path.startswith("/api/quote"):
            q = urllib.parse.urlparse(self.path).query
            syms = urllib.parse.parse_qs(q).get("symbols", [""])[0].split(",")
            syms = [s for s in syms if s]
            out = [None]*len(syms); ths = []
            def work(i, s): out[i] = fetch_symbol(s)
            for i, s in enumerate(syms):
                t = threading.Thread(target=work, args=(i, s)); t.start(); ths.append(t)
            for t in ths: t.join()
            body = json.dumps([o for o in out if o]).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/ask"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            q = qs.get("q", [""])[0]; eng = qs.get("engine", ["gemini"])[0]
            uid = qs.get("uid", [""])[0].strip(); page = qs.get("page", [""])[0]
            if not q.strip(): out = {"answer": "נא להזין שאלה.", "demo": True}
            elif eng == "claude": out = ask_claude(q)
            else: out = ask_gemini(q)
            if uid and q.strip() and not out.get("demo"):
                _log_history(uid, qs.get("kind", ["query"])[0], qs.get("title", [""])[0] or q, q, out.get("answer", ""), page)
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/me"):
            # self-lookup by the subscriber id the browser holds (agro_sub_id) — returns plan + join date
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            sid = qs.get("id", [""])[0].strip()
            rec = None
            for r in _SUBS:
                if r.get("id") == sid:
                    rec = r; break
            if rec:
                out = {"found": True, "name": rec.get("name", ""), "org": rec.get("org", ""),
                       "field": rec.get("field", ""), "plan": rec.get("plan", "regular"),
                       "role": rec.get("role", ""), "ts": rec.get("ts", "")}
            else:
                out = {"found": False}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/research"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_research(qs.get("q", [""])[0], qs.get("from", ["2021-01-01"])[0], qs.get("scope", ["il"])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/weather"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            lat = qs.get("lat", ["31.31"])[0]; lon = qs.get("lon", ["34.62"])[0]
            out = fetch_weather(lat, lon)
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/agroindex"):
            body = json.dumps(compute_agroindex(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/campaigns"):
            body = json.dumps(list_campaigns(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/trade"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_trade(qs.get("cmd", ["1001"])[0], qs.get("flow", ["X"])[0],
                              qs.get("reporter", ["376"])[0], qs.get("period", ["2023"])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/cannabis"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_cannabis(qs.get("ds", ["holders"])[0], qs.get("q", [""])[0],
                                 min(60, int(qs.get("limit", ["40"])[0] or 40)))
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/flora"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_flora(qs.get("q", [""])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/company_stats"):
            out = fetch_company_stats()
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/companies"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_companies(qs.get("q", ["חקלאות"])[0], min(50, int(qs.get("limit", ["30"])[0] or 30)))
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/appstore"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_appstore(qs.get("q", ["agriculture"])[0], qs.get("country", ["us"])[0], min(60, int(qs.get("limit", ["40"])[0] or 40)))
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/books"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_books(qs.get("q", ["agriculture"])[0], min(48, int(qs.get("num", ["30"])[0] or 30)), qs.get("lang", [""])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/patents"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_patents(qs.get("q", ["agriculture"])[0], min(50, int(qs.get("num", ["30"])[0] or 30)))
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/googleplay"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_googleplay(qs.get("q", ["agriculture"])[0], min(24, int(qs.get("limit", ["15"])[0] or 15)))
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/pesticides"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_pesticides(qs.get("q", [""])[0], min(50, int(qs.get("limit", ["25"])[0] or 25)))
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/govdata"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_govdata(qs.get("q", ["חקלאות"])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/lake"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_lake(qs.get("ds", ["climate"])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/compare"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_compare(qs.get("ds", ["foodprod"])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/jobs"):
            # aggregate agri job posts (with real source + date), Israeli sources only
            q = 'דרושים חקלאות OR "דרוש לחקלאות" OR "עובדים חקלאיים" OR קטיף דרושים OR "כוח אדם חקלאי" OR חממה דרושים'
            out = fetch_news(q, "il")
            items = [{"title": it.get("title",""), "link": it.get("link",""),
                      "source": it.get("source",""), "date": it.get("date","")}
                     for it in out.get("items", [])][:24]
            body = json.dumps({"items": items}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/news"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_news(qs.get("q", [""])[0], qs.get("region", ["world"])[0])
            # attach already-cached og:image inline so the client needs no extra requests
            items = [dict(it) for it in out.get("items", [])]
            for it in items:
                c = OGCACHE.get(it.get("link"))
                if c and c[1].get("image"):
                    it["image"] = c[1]["image"]
            try: prewarm_og(items)   # warm the rest in the background for next load
            except Exception: pass
            body = json.dumps({"items": items}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/sitemap"):
            body = json.dumps(scan_sitemap(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/journal"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            out = fetch_journal(qs.get("issn", [""])[0])
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/docs"):
            _q = urllib.parse.urlparse(self.path).query
            _id = urllib.parse.parse_qs(_q).get("id", [""])[0]
            if _id:
                try:
                    _out = drive_content(_id)
                except Exception as _e:
                    _out = {"ok": False, "content": "", "error": str(_e)[:120]}
                _b = json.dumps(_out, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.end_headers(); self.wfile.write(_b); return
            try:
                _docs = drive_list()
            except Exception as _e:
                print("drive_list fail, local fallback:", _e); _docs = load_docs()[-500:]
            body = json.dumps({"docs": _docs}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/comments"):
            body = json.dumps({"comments": load_comments()[-200:]}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/ogimage"):
            q = urllib.parse.urlparse(self.path).query
            u = urllib.parse.parse_qs(q).get("url", [""])[0]
            out = fetch_ogimage(u) if u else {"image": None}
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/subs-export"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if not _admin_token_valid(q.get("token", [""])[0]):
                self.send_response(403); self.end_headers(); self.wfile.write(b"forbidden"); return
            import io, csv
            with _SUBS_LOCK: rows = list(_SUBS)
            buf = io.StringIO(); w = csv.writer(buf)
            w.writerow(["time", "provider", "name", "email", "org", "field", "plan", "role"])
            for r in rows:
                w.writerow([r.get("ts",""), r.get("provider",""), r.get("name",""), r.get("email",""), r.get("org",""), r.get("field",""), r.get("plan",""), r.get("role","user")])
            body = ("﻿" + buf.getvalue()).encode("utf-8")   # BOM so Excel reads Hebrew
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=agrodata-subscribers.csv")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/admins-list"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if not _admin_token_valid(q.get("token", [""])[0]):
                self.send_response(403); self.end_headers(); self.wfile.write(b"forbidden"); return
            team = [{"name": a.get("name", ""), "username": a.get("username", ""),
                     "role": a.get("role", "מנהל"), "ts": a.get("ts", "")} for a in _ADMINS]
            out = {"ok": True,
                   "owner": {"name": OWNER_NAME, "username": OWNER_USER, "role": "מנהל ראשי", "owner": True},
                   "team": team}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/subs-list"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            tok = q.get("token", [""])[0] or (self.headers.get("X-Admin-Token") or "")
            if not _admin_token_valid(tok):
                self.send_response(403); self.end_headers(); self.wfile.write(b"forbidden"); return
            with _SUBS_LOCK:
                reg, prem = _subs_counts()
                prov = {}; daycnt = {}
                for r in _SUBS:
                    if r.get("role") == "admin": continue   # keep customer stats clean
                    p = r.get("provider") or "other"; prov[p] = prov.get(p, 0) + 1
                    day = (r.get("ts") or "")[:10]
                    if day: daycnt[day] = daycnt.get(day, 0) + 1
                today = datetime.date.today(); series = []
                for i in range(6, -1, -1):
                    d = today - datetime.timedelta(days=i)
                    series.append({"day": d.strftime("%d/%m"), "count": daycnt.get(d.strftime("%Y-%m-%d"), 0)})
                out = {"ok": True, "total": reg + prem, "regular": reg, "premium": prem,
                       "byProvider": prov, "byDay": series,
                       "items": list(_SUBS[-20:])[::-1]}   # last 20, newest first
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/subs"):
            with _SUBS_LOCK:
                reg, prem = _subs_counts()
                out = {"ok": True, "regular": reg, "premium": prem}
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/mydata"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            uid = (qs.get("id", [""])[0] or "").strip()
            with _UD_LOCK:
                b = _ud_bucket(uid) if uid else {"datasets": [], "projects": [], "history": []}
                out = {"ok": True, "datasets": b.get("datasets", []), "projects": b.get("projects", []), "history": b.get("history", [])}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/stats"):
            with _VISITS_LOCK:
                out = {"ok": True, "total": _VISITS_TOTAL, "today": _VISITS_TODAY,
                       "uniqueTotal": len(_UNIQUE_TOTAL), "uniqueToday": len(_UNIQUE_TODAY)}
            _today = il_now().strftime("%Y-%m-%d")
            _ltot = 0; _ltoday = 0
            with _SUBS_LOCK:
                for _r in _SUBS:
                    _n = int(_r.get("logins", 0) or 0); _ltot += _n
                    if _n and str(_r.get("last_login", ""))[:10] == _today: _ltoday += 1
            out["loginsTotal"] = _ltot; out["loginsToday"] = _ltoday
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        _pp = urllib.parse.urlparse(self.path).path
        if (_pp == "/" or _pp.endswith(".html")) and _pp != "/admin.html":
            try:
                _ip = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip() or (self.client_address[0] if self.client_address else "")
                visits_bump(_ip)
            except Exception: pass
        return super().do_GET()
    def do_POST(self):
        if self.path.startswith("/api/mydata-save"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            uid = str(data.get("id") or "").strip()
            kind = str(data.get("kind") or "")
            item = data.get("item") or {}
            if not uid or kind not in ("dataset", "project") or not isinstance(item, dict):
                out = {"ok": False, "error": "bad-request"}
            else:
                item["ts"] = il_now().strftime("%Y-%m-%d %H:%M")
                with _UD_LOCK:
                    b = _ud_bucket(uid)
                    key = "datasets" if kind == "dataset" else "projects"
                    b[key].insert(0, item)
                    del b[key][40:]   # cap history
                    _save_userdata()
                out = {"ok": True}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/tohe"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            texts = [t for t in (data.get("texts") or []) if isinstance(t, str)][:60]
            try:
                m = translate_to_hebrew(texts)
            except Exception as _e:
                print("tohe endpoint fail:", _e); m = {t: t for t in texts}
            body = json.dumps({"ok": True, "map": m}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/translate"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            lang = (data.get("lang") or "").strip()
            texts = [t for t in (data.get("texts") or []) if isinstance(t, str)][:1200]
            try:
                m = translate_batch(texts, lang)
            except Exception as _e:
                print("translate endpoint fail:", _e); m = {t: t for t in texts}
            body = json.dumps({"ok": True, "map": m}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/admin-google"):
            # Google sign-in for the admin panel: verify the Google ID token, admit only ADMIN_EMAILS
            out = {"ok": False}
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
                cred = str(data.get("credential") or "")
                if cred:
                    r = urllib.request.urlopen("https://oauth2.googleapis.com/tokeninfo?id_token=" + urllib.parse.quote(cred), timeout=10)
                    info = json.loads(r.read().decode("utf-8"))
                    email = str(info.get("email") or "").lower()
                    if (info.get("aud") == GOOGLE_CLIENT_ID and str(info.get("email_verified")).lower() == "true"
                            and info.get("iss") in ("accounts.google.com", "https://accounts.google.com")
                            and email in (ADMIN_EMAILS | {"krispelitzik@gmail.com"})):
                        out = {"ok": True, "token": _new_admin_token(), "role": "owner", "email": email}
                    else:
                        why = ("aud" if info.get("aud") != GOOGLE_CLIENT_ID else
                               "unverified" if str(info.get("email_verified")).lower() != "true" else
                               "iss" if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com") else "email")
                        print("admin-google rejected:", why, email, sorted(ADMIN_EMAILS))
                        out = {"ok": False, "error": "not-admin", "why": why, "email": email}
            except Exception as e:
                print("admin-google fail:", e)
                out = {"ok": False, "error": "verify-failed", "why": str(e)[:120]}
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/admin-login") or self.path.startswith("/api/admin-logout"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            if self.path.startswith("/api/admin-logout"):
                _ADMIN_TOKENS.pop(str(data.get("token") or ""), None)
                out = {"ok": True}
            else:
                pw = str(data.get("password") or "")
                uname = str(data.get("username") or "").strip()
                if ADMIN_PASSWORD and pw == ADMIN_PASSWORD:
                    out = {"ok": True, "token": _new_admin_token(), "role": "owner"}
                elif _find_admin(uname, pw):
                    out = {"ok": True, "token": _new_admin_token(), "role": "team"}
                else:
                    out = {"ok": False}
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/admin-add") or self.path.startswith("/api/admin-remove"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            if not _admin_token_valid(str(data.get("token") or "")):
                out = {"ok": False, "error": "unauthorized"}
            elif self.path.startswith("/api/admin-add"):
                import time as _t
                uname = str(data.get("username") or "").strip()
                pw = str(data.get("password") or "")
                if not uname or not pw:
                    out = {"ok": False, "error": "missing"}
                else:
                    with _ADMINS_LOCK:
                        _ADMINS[:] = [a for a in _ADMINS if a.get("username", "").lower() != uname.lower()]
                        _ADMINS.append({"name": str(data.get("name") or "").strip(), "username": uname,
                                        "pw": _hash_pw(pw), "role": str(data.get("role") or "מנהל").strip(),
                                        "ts": _t.strftime("%Y-%m-%d %H:%M")})
                        _save_admins()
                    out = {"ok": True}
            else:
                uname = str(data.get("username") or "").strip().lower()
                with _ADMINS_LOCK:
                    _ADMINS[:] = [a for a in _ADMINS if a.get("username", "").lower() != uname]
                    _save_admins()
                out = {"ok": True}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/sub-remove"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            if not _admin_token_valid(str(data.get("token") or "")):
                out = {"ok": False, "error": "unauthorized"}
            else:
                sid = str(data.get("id") or "")
                removed = 0
                with _SUBS_LOCK:
                    before = len(_SUBS)
                    _SUBS[:] = [r for r in _SUBS if r.get("id") != sid]
                    removed = before - len(_SUBS)
                    if removed: _save_subs()
                    reg, prem = _subs_counts()
                out = {"ok": True, "removed": removed, "regular": reg, "premium": prem}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/subs-dedup"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            if not _admin_token_valid(str(data.get("token") or "")):
                out = {"ok": False, "error": "unauthorized"}
            else:
                removed = 0
                with _SUBS_LOCK:
                    keep = []; first_by_email = {}
                    for r in _SUBS:
                        em = (r.get("email") or "").strip().lower()
                        if not em:                       # no email → can't dedup, keep as-is
                            keep.append(r); continue
                        prev = first_by_email.get(em)
                        if prev is None:                 # first time this email appears — keep it
                            first_by_email[em] = r; keep.append(r)
                        else:                            # duplicate — merge into the original, drop this one
                            prev["logins"] = int(prev.get("logins", 0) or 0) + int(r.get("logins", 0) or 0)
                            if r.get("plan") == "premium": prev["plan"] = "premium"
                            if r.get("role") == "admin": prev["role"] = "admin"
                            if not prev.get("name") and r.get("name"): prev["name"] = r.get("name")
                            ll = str(r.get("last_login", ""));
                            if ll > str(prev.get("last_login", "")): prev["last_login"] = ll
                            removed += 1
                    if removed:
                        _SUBS[:] = keep; _save_subs()
                    reg, prem = _subs_counts()
                out = {"ok": True, "removed": removed, "regular": reg, "premium": prem}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/search-quota"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            sid = str(data.get("id") or "")
            feature = str(data.get("feature") or "search")
            _limits = {"search": int(os.environ.get("FREE_SEARCH_LIMIT", "5")),
                       "innovation": int(os.environ.get("FREE_INNOVATION_LIMIT", "5")),
                       "markets": int(os.environ.get("FREE_MARKETS_LIMIT", "5")),
                       "expo": int(os.environ.get("FREE_EXPO_LIMIT", "5"))}
            limit = _limits.get(feature, 5)
            ckey = "searches" if feature == "search" else (feature + "_searches")
            with _SUBS_LOCK:
                rec = None
                for r in _SUBS:
                    if r.get("id") == sid: rec = r; break
                if rec is None:
                    out = {"ok": True, "allowed": True, "unknown": True}
                elif rec.get("role") == "admin" or rec.get("plan") == "premium":
                    out = {"ok": True, "allowed": True, "unlimited": True}
                else:
                    used = int(rec.get(ckey, 0) or 0) + 1
                    rec[ckey] = used; _save_subs()
                    out = {"ok": True, "allowed": used <= limit, "used": used, "limit": limit, "feature": feature, "plan": rec.get("plan", "regular")}
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/subscribe") or self.path.startswith("/api/upgrade"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            def _s(k):
                v = data.get(k)
                return (str(v)[:200].strip() if v is not None else "")
            new_id = ""
            with _SUBS_LOCK:
                if self.path.startswith("/api/upgrade"):
                    sid = _s("id"); done = False
                    for r in _SUBS:
                        if r.get("id") == sid: r["plan"] = "premium"; done = True; break
                    if not done:
                        for r in reversed(_SUBS):
                            if r.get("plan") != "premium": r["plan"] = "premium"; break
                else:
                    em = _s("email").lower()
                    existing = None
                    if em:
                        for r in _SUBS:
                            if (r.get("email") or "").lower() == em:
                                existing = r; break
                    if existing:
                        # returning user (login from another device) — recognize, DON'T duplicate
                        new_id = existing.get("id", ""); new_role = existing.get("role", "user")
                        new_name = existing.get("name", "") or _s("name")
                        if not existing.get("name") and _s("name"): existing["name"] = _s("name")
                        existing["logins"] = int(existing.get("logins", 0) or 0) + 1
                        existing["last_login"] = il_now().strftime("%Y-%m-%d %H:%M")
                    elif data.get("login"):
                        # login-only: email not found → don't create a record
                        body = json.dumps({"ok": False, "notfound": True}).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers(); self.wfile.write(body); return
                    else:
                        new_id = "s%d_%d" % (len(_SUBS) + 1, int(time.time()))
                        new_role = "admin" if em in ADMIN_EMAILS else "user"
                        new_name = _s("name")
                        _SUBS.append({"id": new_id,
                                      "ts": il_now().strftime("%Y-%m-%d %H:%M"),
                                      "provider": _s("provider"), "name": _s("name"), "email": _s("email"),
                                      "org": _s("org"), "field": _s("field"),
                                      "plan": "premium" if new_role == "admin" else "regular", "role": new_role})
                _save_subs()
                reg, prem = _subs_counts()
                out = {"ok": True, "regular": reg, "premium": prem}
                if new_id: out["id"] = new_id; out["role"] = new_role; out["name"] = new_name; out["returning"] = bool(existing) if not self.path.startswith("/api/upgrade") else False
            body = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/ask"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            q = (data.get("q") or "").strip(); eng = data.get("engine", "gemini"); media = data.get("media") or []
            history = data.get("history") or []   # follow-up conversation turns (Claude only)
            if data.get("repo") and q and not media:
                try:
                    _ctx = repo_context(q)
                    if _ctx: q = _ctx + "השאלה/המשימה: " + q
                except Exception as _e:
                    print("repo_context fail:", _e)
            if not q:
                out = {"answer": "נא להזין שאלה.", "demo": True}
            elif media:
                out = ask_gemini_media(q, media)      # מולטימודאל תמיד דרך Gemini
            elif eng == "claude":
                out = ask_claude(q, history)          # history → follow-up context
            else:
                out = ask_gemini(q)
            _uid = str(data.get("uid") or "").strip()
            if _uid and q and not out.get("demo"):
                _log_history(_uid, data.get("kind") or "query", data.get("title") or (data.get("q") or ""), data.get("q") or "", out.get("answer", ""), data.get("page") or "")
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/xlsx"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            text = extract_spreadsheet(data.get("data", ""), data.get("mime", ""), data.get("name", ""))
            body = json.dumps({"ok": bool(text), "text": text}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/apply"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            rec = save_application(data)
            body = json.dumps({"ok": True, "id": rec.get("ts")}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/campaign") or self.path.startswith("/api/pledge"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            if self.path.startswith("/api/pledge"):
                out = pledge_campaign(data.get("id"), data.get("amount"), data.get("name")) or {"ok": False}
            else:
                c = create_campaign(data); out = {"ok": True, "id": c.get("id")}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200 if out.get("ok") else 400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/comments"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            item = add_comment(data.get("name"), data.get("text"), data.get("image"), data.get("parent"))
            out = {"ok": bool(item), "comment": item}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200 if item else 400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        if self.path.startswith("/api/docs"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except Exception:
                data = {}
            try:
                dout = drive_send(data)
                if isinstance(dout, dict):
                    body = json.dumps(dout, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers(); self.wfile.write(body); return
            except Exception as de:
                print("drive_send fail, local fallback:", de)
            try:
                docs = load_docs()
                act = data.get("action", "add")
                if act == "delete":
                    did = data.get("id"); docs = [d for d in docs if d.get("id") != did]; save_docs(docs)
                    out = {"ok": True}
                else:
                    title = (data.get("title") or "").strip()
                    if not title:
                        out = {"ok": False, "error": "title required"}
                    else:
                        rec = {
                            "id": str(int(time.time() * 1000)) + os.urandom(2).hex(),
                            "ts": int(time.time()),
                            "title": title[:160],
                            "by": (data.get("by") or "").strip()[:60] or "אנונימי",
                            "cat": (data.get("cat") or "מסמך")[:24],
                            "status": (data.get("status") or "").strip()[:24],
                            "note": (data.get("note") or "").strip()[:600],
                            "link": (data.get("link") or "").strip()[:600],
                            "fname": "",
                        }
                        if data.get("file"):
                            saved = save_docfile(data["file"], data.get("name") or title)
                            if saved:
                                rec["link"] = "/" + saved
                                rec["fname"] = (data.get("name") or "")[:80]
                        docs.append(rec); docs = docs[-500:]; save_docs(docs)
                        out = {"ok": True, "doc": rec}
            except Exception as e:
                print("ERR /api/docs write:", e)
                out = {"ok": False, "error": "save failed: " + str(e)[:120]}
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200 if out.get("ok") else 400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(body); return
        self.send_response(404); self.end_headers()

socketserver.ThreadingTCPServer.allow_reuse_address = True
threading.Thread(target=_visits_flusher, daemon=True).start()
_daystats_load()
threading.Thread(target=_daystats_saver, daemon=True).start()
with socketserver.ThreadingTCPServer((HOST, PORT), H) as httpd:
    print(f"AgroData live server → http://localhost:{PORT}/agro-stock.html")
    httpd.serve_forever()
