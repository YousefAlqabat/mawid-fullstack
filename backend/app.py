import os, sqlite3, secrets, hashlib, hmac, time, re, json, smtplib, ssl, threading
from pathlib import Path
from datetime import datetime, date, time as dt_time, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import contextmanager, asynccontextmanager
from email.message import EmailMessage
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("MAWID_DB", str(ROOT / "data" / "mawid.sqlite3")))
COOKIE = "mawid_session"
SECURE = os.getenv("MAWID_SECURE_COOKIE", "0") == "1"


def fail(code, msg):
    raise HTTPException(code, msg)


@contextmanager
def db(write=False):
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=10000")
    try:
        if write:
            c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def rows(c, q, p=()):
    return [dict(r) for r in c.execute(q, p)]


def one(c, q, p=()):
    r = c.execute(q, p).fetchone()
    return dict(r) if r else None


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def stamp(d):
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def hashpw(p):
    salt = secrets.token_hex(16)
    return salt + ":" + hashlib.scrypt(p.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()


def verify(p, s):
    try:
        salt, expected = s.split(":")
        return hmac.compare_digest(
            expected, hashlib.scrypt(p.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
        )
    except ValueError:
        return False


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def email_valid(s):
    s = s.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", s) or len(s) > 254:
        fail(422, "البريد الإلكتروني غير صالح")
    return s


def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript((ROOT / "backend" / "schema.sql").read_text())
    with db(True) as c:
        c.execute(
            "INSERT OR IGNORE INTO settings VALUES(1,'مركز أفق','hello@example.com','0500000000','Asia/Riyadh','SAR','09:00','17:00','0,1,2,3,6',24)"
        )
        if not one(c, "SELECT id FROM users WHERE role='admin'"):
            admin = os.getenv("MAWID_ADMIN_EMAIL", "admin@mawid.local")
            pw = os.getenv("MAWID_ADMIN_PASSWORD")
            if not pw:
                pw = secrets.token_urlsafe(15)
                print(f"Initial admin: {admin} / {pw}", flush=True)
            if len(pw) < 12:
                raise RuntimeError("MAWID_ADMIN_PASSWORD must have at least 12 characters")
            c.execute(
                "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                ("مدير النظام", admin.lower(), hashpw(pw)),
            )
            if os.getenv("MAWID_SEED_DEMO", "1") == "1":
                for name, cat, desc, duration, price in [
                    (
                        "استشارة أولية",
                        "استشارات",
                        "جلسة لفهم احتياجاتك وتحديد خطة مناسبة.",
                        30,
                        15000,
                    ),
                    (
                        "جلسة متابعة",
                        "متابعة",
                        "متابعة تقدمك مع المختص والإجابة عن أسئلتك.",
                        45,
                        20000,
                    ),
                    ("تقييم شامل", "تقييم", "تقييم مفصل مع توصيات وخطوات عملية.", 60, 30000),
                    ("جلسة تدريب فردية", "تدريب", "جلسة تطبيقية مخصصة لتطوير مهاراتك.", 60, 25000),
                ]:
                    c.execute(
                        "INSERT INTO services(name,category,description,duration,price) VALUES(?,?,?,?,?)",
                        (name, cat, desc, duration, price),
                    )
                for name, email, title in [
                    ("ليان أحمد", "layan@mawid.local", "أخصائية استشارات"),
                    ("عمر خالد", "omar@mawid.local", "مستشار"),
                    ("مريم حسن", "maryam@mawid.local", "مدربة"),
                ]:
                    sid = c.execute(
                        "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'staff')",
                        (name, email, hashpw(secrets.token_urlsafe(20))),
                    ).lastrowid
                    c.execute("INSERT INTO staff(id,title) VALUES(?,?)", (sid, title))
                    c.execute("INSERT INTO staff_services SELECT ?,id FROM services", (sid,))


def config(c):
    return one(c, "SELECT * FROM settings WHERE id=1")


def safe_user(c, uid):
    return one(c, "SELECT id,name,email,role,phone,active FROM users WHERE id=?", (uid,))


def user(request: Request):
    token = request.cookies.get(COOKIE, "")
    with db() as c:
        u = one(
            c,
            "SELECT u.id,u.name,u.email,u.role,u.phone,u.active FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.active=1",
            (digest(token), int(time.time())),
        )
    if not u:
        fail(401, "يرجى تسجيل الدخول")
    return u


def admin(u=Depends(user)):
    if u["role"] != "admin":
        fail(403, "غير مصرح لك بهذه العملية")
    return u


def team(u=Depends(user)):
    if u["role"] == "customer":
        fail(403, "غير مصرح لك بهذه العملية")
    return u


def session(c, response, uid):
    token = secrets.token_urlsafe(32)
    c.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?)", (digest(token), uid, int(time.time()) + 86400 * 7)
    )
    response.set_cookie(
        COOKIE, token, max_age=86400 * 7, httponly=True, samesite="strict", secure=SECURE, path="/"
    )


def audit(c, uid, action, eid=None):
    c.execute("INSERT INTO audit_log(actor_id,action,entity_id) VALUES(?,?,?)", (uid, action, eid))


def notify(c, uid, aid, kind, title, body):
    nid = c.execute(
        "INSERT OR IGNORE INTO notifications(user_id,appointment_id,kind,title,body) VALUES(?,?,?,?,?)",
        (uid, aid, kind, title, body),
    )
    if nid.rowcount and os.getenv("SMTP_HOST"):
        u = safe_user(c, uid)
        c.execute(
            "INSERT INTO email_outbox(notification_id,recipient,subject,body) VALUES(?,?,?,?)",
            (nid.lastrowid, u["email"], title, body),
        )


def notify_booking(c, a, kind, title):
    cfg = config(c)
    local = datetime.fromisoformat(a["start_at"]).astimezone(ZoneInfo(cfg["timezone"]))
    svc = one(c, "SELECT name FROM services WHERE id=?", (a["service_id"],))
    body = f"{svc['name']} — {local:%Y-%m-%d %H:%M} ({cfg['timezone']}) — #{a['id']}"
    recipients = {a["customer_id"], a["staff_id"]} | {
        r["id"] for r in rows(c, "SELECT id FROM users WHERE role='admin' AND active=1")
    }
    for uid in recipients:
        notify(c, uid, a["id"], kind, title, body)


def reminders():
    with db(True) as c:
        cfg = config(c)
        n = now()
        upcoming = rows(
            c,
            "SELECT * FROM appointments WHERE status IN ('pending','confirmed') AND start_at>? AND start_at<=?",
            (stamp(n), stamp(n + timedelta(hours=cfg["reminder_hours"]))),
        )
        for a in upcoming:
            notify_booking(c, a, "reminder", "تذكير: لديك موعد قريب")


def deliver():
    if not os.getenv("SMTP_HOST"):
        return
    with db() as c:
        pending = rows(
            c,
            "SELECT * FROM email_outbox WHERE status='pending' AND attempts<5 ORDER BY id LIMIT 10",
        )
    for m in pending:
        try:
            msg = EmailMessage()
            msg["From"] = os.environ["SMTP_FROM"]
            msg["To"] = m["recipient"]
            msg["Subject"] = m["subject"]
            msg.set_content(m["body"])
            with smtplib.SMTP(
                os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=10
            ) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if os.getenv("SMTP_USER"):
                    smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(msg)
            with db(True) as c:
                c.execute(
                    "UPDATE email_outbox SET status='sent',attempts=attempts+1,error=NULL WHERE id=?",
                    (m["id"],),
                )
        except Exception as e:
            with db(True) as c:
                c.execute(
                    "UPDATE email_outbox SET attempts=attempts+1,error=?,status=CASE WHEN attempts>=4 THEN 'failed' ELSE 'pending' END WHERE id=?",
                    (str(e)[:300], m["id"]),
                )


@asynccontextmanager
async def lifespan(app):
    init()
    stop = threading.Event()

    def work():
        while not stop.is_set():
            try:
                reminders()
                deliver()
            except Exception as e:
                print("Reminder worker:", e, flush=True)
            stop.wait(60)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    yield
    stop.set()
    t.join(timeout=2)


app = FastAPI(title="MAWID API", version="2.0", lifespan=lifespan)


@app.middleware("http")
async def protection(request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin != os.getenv("MAWID_ORIGIN", str(request.base_url).rstrip("/")):
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": "طلب من مصدر غير مسموح"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class Register(Login):
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(default="", max_length=40)


class Password(BaseModel):
    old_password: str = Field(max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


# Simple process-local throttling; use reverse proxy or shared limiter in production.
_attempts = {}
_lock = threading.Lock()


def throttle(request):
    key = request.client.host if request.client else "unknown"
    t = time.monotonic()
    with _lock:
        for k, v in list(_attempts.items()):
            if not v or t - v[-1] > 600:
                del _attempts[k]
        v = [x for x in _attempts.get(key, []) if t - x < 60]
        if len(v) >= 15:
            fail(429, "محاولات كثيرة، حاول بعد دقيقة")
        _attempts[key] = v + [t]


@app.post("/api/auth/register")
def register(p: Register, request: Request, response: Response):
    throttle(request)
    em = email_valid(p.email)
    if len(p.password) < 12 or len(p.name.strip()) < 2:
        fail(422, "الاسم مطلوب وكلمة المرور 12 حرفاً على الأقل")
    with db(True) as c:
        if one(c, "SELECT id FROM users WHERE email=?", (em,)):
            fail(409, "البريد مسجل بالفعل")
        uid = c.execute(
            "INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,'customer',?)",
            (p.name.strip(), em, hashpw(p.password), p.phone),
        ).lastrowid
        session(c, response, uid)
        return safe_user(c, uid)


@app.post("/api/auth/login")
def login(p: Login, request: Request, response: Response):
    throttle(request)
    with db(True) as c:
        u = one(c, "SELECT * FROM users WHERE email=?", (p.email.strip().lower(),))
        if not u or not u["active"] or not verify(p.password, u["password_hash"]):
            fail(401, "بيانات الدخول غير صحيحة")
        session(c, response, u["id"])
        return safe_user(c, u["id"])


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    with db(True) as c:
        c.execute(
            "DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies.get(COOKIE, "")),)
        )
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(u=Depends(user)):
    return u


@app.post("/api/auth/password")
def password(p: Password, request: Request, response: Response, u=Depends(user)):
    throttle(request)
    with db(True) as c:
        if not verify(
            p.old_password,
            one(c, "SELECT password_hash FROM users WHERE id=?", (u["id"],))["password_hash"],
        ):
            fail(403, "كلمة المرور الحالية غير صحيحة")
        c.execute("UPDATE users SET password_hash=? WHERE id=?", (hashpw(p.new_password), u["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        session(c, response, u["id"])
        return {"ok": True}


@app.get("/api/catalog")
def catalog():
    with db() as c:
        cfg = config(c)
        return {
            "settings": cfg,
            "services": rows(c, "SELECT * FROM services WHERE active=1 ORDER BY id"),
            "staff": rows(
                c,
                "SELECT u.id,u.name,s.title,s.bio FROM staff s JOIN users u ON u.id=s.id WHERE u.active=1",
            ),
            "assignments": rows(c, "SELECT staff_id,service_id FROM staff_services"),
        }


def slot_context(c, service_id, staff_id):
    svc = one(c, "SELECT * FROM services WHERE id=? AND active=1", (service_id,))
    staff = one(
        c,
        "SELECT u.id FROM users u JOIN staff_services ss ON ss.staff_id=u.id WHERE u.id=? AND u.active=1 AND ss.service_id=?",
        (staff_id, service_id),
    )
    if not svc or not staff:
        fail(422, "الخدمة أو الموظف غير متاح")
    return svc, config(c)


def bounds(cfg, day):
    tz = ZoneInfo(cfg["timezone"])
    return (
        datetime.combine(day, dt_time.fromisoformat(cfg["open_time"]), tz),
        datetime.combine(day, dt_time.fromisoformat(cfg["close_time"]), tz),
    )


def overlap(c, sid, cid, a, b, ignore=0):
    return one(
        c,
        "SELECT id FROM appointments WHERE id<>? AND status IN ('pending','confirmed','completed') AND (staff_id=? OR customer_id=?) AND start_at<? AND end_at>?",
        (ignore, sid, cid, stamp(b), stamp(a)),
    )


@app.get("/api/slots")
def slots(service_id: int, staff_id: int, day: date):
    with db() as c:
        svc, cfg = slot_context(c, service_id, staff_id)
        a, b = bounds(cfg, day)
        out = []
        if str(day.weekday()) not in cfg["days"].split(","):
            return {"slots": out}
        while a + timedelta(minutes=svc["duration"]) <= b:
            end = a + timedelta(minutes=svc["duration"])
            if now() < a <= now() + timedelta(days=365) and not overlap(c, staff_id, -1, a, end):
                out.append({"start_at": stamp(a), "label": a.strftime("%H:%M")})
            a += timedelta(minutes=15)
        return {"slots": out}


class Booking(BaseModel):
    service_id: int
    staff_id: int
    start_at: datetime
    customer_id: int | None = None
    notes: str = Field(default="", max_length=1000)


def validate_booking(c, p, customer, ignore=0):
    svc, cfg = slot_context(c, p.service_id, p.staff_id)
    if p.start_at.tzinfo is None:
        fail(422, "يجب تحديد المنطقة الزمنية")
    a = p.start_at.astimezone(ZoneInfo(cfg["timezone"]))
    b = a + timedelta(minutes=svc["duration"])
    start, end = bounds(cfg, a.date())
    if (
        a <= now()
        or a > now() + timedelta(days=365)
        or str(a.weekday()) not in cfg["days"].split(",")
        or a < start
        or b > end
        or (a - start).total_seconds() % 900 != 0
    ):
        fail(422, "الموعد خارج ساعات العمل أو غير صالح")
    if overlap(c, p.staff_id, customer, a, b, ignore):
        fail(409, "هذا الموعد يتعارض مع حجز قائم")
    return svc, stamp(a), stamp(b)


@app.post("/api/appointments", status_code=201)
def book(p: Booking, u=Depends(user)):
    with db(True) as c:
        cid = u["id"] if u["role"] == "customer" else p.customer_id
        if u["role"] == "staff" and p.staff_id != u["id"]:
            fail(403, "لا يمكنك الحجز لموظف آخر")
        if not one(c, "SELECT id FROM users WHERE id=? AND role='customer' AND active=1", (cid,)):
            fail(422, "اختر عميلاً مسجلاً")
        if u["role"] == "staff" and not one(
            c, "SELECT id FROM appointments WHERE staff_id=? AND customer_id=?", (u["id"], cid)
        ):
            fail(403, "العميل غير مرتبط بحسابك")
        svc, a, b = validate_booking(c, p, cid)
        status = "pending" if u["role"] == "customer" else "confirmed"
        aid = c.execute(
            "INSERT INTO appointments(customer_id,staff_id,service_id,start_at,end_at,status,price,notes) VALUES(?,?,?,?,?,?,?,?)",
            (cid, p.staff_id, p.service_id, a, b, status, svc["price"], p.notes),
        ).lastrowid
        ap = one(c, "SELECT * FROM appointments WHERE id=?", (aid,))
        notify_booking(c, ap, "created", "حجز موعد جديد")
        audit(c, u["id"], "appointment.create", aid)
        return ap


AP_QUERY = "SELECT a.*, cu.name customer_name,st.name staff_name,s.name service_name FROM appointments a JOIN users cu ON cu.id=a.customer_id JOIN users st ON st.id=a.staff_id JOIN services s ON s.id=a.service_id"


@app.get("/api/appointments")
def appointments(u=Depends(user)):
    q, p = (
        ("", ())
        if u["role"] == "admin"
        else (
            " WHERE a.staff_id=?" if u["role"] == "staff" else " WHERE a.customer_id=?",
            (u["id"],),
        )
    )
    with db() as c:
        return rows(c, AP_QUERY + q + " ORDER BY a.start_at DESC", p)


def allowed(c, aid, u):
    a = one(c, "SELECT * FROM appointments WHERE id=?", (aid,))
    if not a:
        fail(404, "الموعد غير موجود")
    if (
        u["role"] == "staff"
        and a["staff_id"] != u["id"]
        or u["role"] == "customer"
        and a["customer_id"] != u["id"]
    ):
        fail(403, "غير مصرح")
    return a


class Status(BaseModel):
    status: str


@app.patch("/api/appointments/{aid}/status")
def status(aid: int, p: Status, u=Depends(user)):
    with db(True) as c:
        a = allowed(c, aid, u)
        transitions = {
            "pending": {"confirmed", "cancelled"},
            "confirmed": {"completed", "cancelled"},
            "completed": set(),
            "cancelled": set(),
        }
        if (
            p.status not in transitions[a["status"]]
            or (
                u["role"] == "customer"
                and (p.status != "cancelled" or a["start_at"] <= stamp(now()))
            )
            or (p.status == "completed" and a["end_at"] > stamp(now()))
        ):
            fail(422, "لا يمكن تغيير حالة هذا الموعد بهذه الطريقة")
        c.execute("UPDATE appointments SET status=? WHERE id=?", (p.status, aid))
        notify_booking(
            c,
            a,
            "status",
            {
                "confirmed": "تم تأكيد الموعد",
                "cancelled": "تم إلغاء الموعد",
                "completed": "تم إكمال الموعد",
            }[p.status],
        )
        audit(c, u["id"], "appointment." + p.status, aid)
        return {"ok": True}


@app.put("/api/appointments/{aid}")
def reschedule(aid: int, p: Booking, u=Depends(user)):
    with db(True) as c:
        a = allowed(c, aid, u)
        if (
            a["status"] not in ("pending", "confirmed")
            or a["start_at"] <= stamp(now())
            or (u["role"] == "staff" and p.staff_id != u["id"])
        ):
            fail(422, "لا يمكن تعديل هذا الموعد")
        svc, start, end = validate_booking(c, p, a["customer_id"], aid)
        c.execute(
            "UPDATE appointments SET staff_id=?,service_id=?,start_at=?,end_at=?,price=?,notes=?,status=? WHERE id=?",
            (
                p.staff_id,
                p.service_id,
                start,
                end,
                svc["price"],
                p.notes,
                "pending" if u["role"] == "customer" else a["status"],
                aid,
            ),
        )
        c.execute(
            "UPDATE notifications SET kind='reminder_old' WHERE appointment_id=? AND kind='reminder'",
            (aid,),
        )
        notify_booking(
            c,
            one(c, "SELECT * FROM appointments WHERE id=?", (aid,)),
            "rescheduled",
            "تم تعديل الموعد",
        )
        audit(c, u["id"], "appointment.reschedule", aid)
        return {"ok": True}


@app.get("/api/notifications")
def notifications(u=Depends(user)):
    reminders()
    with db() as c:
        return rows(
            c, "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 200", (u["id"],)
        )


@app.post("/api/notifications/read")
def read_notifications(u=Depends(user)):
    with db(True) as c:
        c.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (u["id"],))
        return {"ok": True}


@app.get("/api/customers")
def customers(u=Depends(team)):
    with db() as c:
        if u["role"] == "staff":
            return rows(
                c,
                "SELECT DISTINCT u.id,u.name,u.email,u.phone,u.active FROM users u JOIN appointments a ON a.customer_id=u.id WHERE a.staff_id=? ORDER BY u.name",
                (u["id"],),
            )
        return rows(
            c, "SELECT id,name,email,phone,active FROM users WHERE role='customer' ORDER BY id DESC"
        )


class Person(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=254)
    phone: str = Field(default="", max_length=40)
    active: bool = True
    password: str | None = Field(default=None, min_length=12, max_length=256)
    title: str = Field(default="", max_length=100)
    bio: str = Field(default="", max_length=500)
    service_ids: list[int] = Field(default_factory=list, max_length=100)


def save_person(c, p, role, uid=None):
    em = email_valid(p.email)
    if len(p.name.strip()) < 2:
        fail(422, "الاسم مطلوب")
    if one(c, "SELECT id FROM users WHERE email=? AND id<>?", (em, uid or 0)):
        fail(409, "البريد مستخدم")
    if uid:
        if not one(c, "SELECT id FROM users WHERE id=? AND role=?", (uid, role)):
            fail(404, "المستخدم غير موجود")
        c.execute(
            "UPDATE users SET name=?,email=?,phone=?,active=? WHERE id=?",
            (p.name.strip(), em, p.phone, int(p.active), uid),
        )
        if p.password:
            c.execute("UPDATE users SET password_hash=? WHERE id=?", (hashpw(p.password), uid))
            c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    else:
        if not p.password:
            fail(422, "كلمة مرور مطلوبة للحساب الجديد")
        uid = c.execute(
            "INSERT INTO users(name,email,phone,password_hash,role,active) VALUES(?,?,?,?,?,?)",
            (p.name.strip(), em, p.phone, hashpw(p.password), role, int(p.active)),
        ).lastrowid
    if role == "staff":
        c.execute(
            "INSERT INTO staff(id,title,bio) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,bio=excluded.bio",
            (uid, p.title, p.bio),
        )
        c.execute("DELETE FROM staff_services WHERE staff_id=?", (uid,))
        for sid in set(p.service_ids):
            if not one(c, "SELECT id FROM services WHERE id=?", (sid,)):
                fail(422, "خدمة غير موجودة")
            c.execute("INSERT INTO staff_services VALUES(?,?)", (uid, sid))
    return safe_user(c, uid)


@app.post("/api/customers")
def create_customer(p: Person, u=Depends(admin)):
    with db(True) as c:
        return save_person(c, p, "customer")


@app.put("/api/customers/{uid}")
def edit_customer(uid: int, p: Person, u=Depends(admin)):
    with db(True) as c:
        return save_person(c, p, "customer", uid)


@app.get("/api/staff")
def staff_list(u=Depends(admin)):
    with db() as c:
        out = rows(
            c,
            "SELECT u.id,u.name,u.email,u.phone,u.active,s.title,s.bio FROM staff s JOIN users u ON u.id=s.id ORDER BY u.id",
        )
        for r in out:
            r["service_ids"] = [
                x["service_id"]
                for x in rows(
                    c, "SELECT service_id FROM staff_services WHERE staff_id=?", (r["id"],)
                )
            ]
        return out


@app.post("/api/staff")
def create_staff(p: Person, u=Depends(admin)):
    with db(True) as c:
        return save_person(c, p, "staff")


@app.put("/api/staff/{uid}")
def edit_staff(uid: int, p: Person, u=Depends(admin)):
    with db(True) as c:
        return save_person(c, p, "staff", uid)


class Service(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    category: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=1000)
    duration: int = Field(ge=15, le=480)
    price: int = Field(ge=0, le=100000000)
    active: bool = True


@app.get("/api/services")
def services(u=Depends(admin)):
    with db() as c:
        return rows(c, "SELECT * FROM services ORDER BY id")


@app.post("/api/services")
def create_service(p: Service, u=Depends(admin)):
    with db(True) as c:
        sid = c.execute(
            "INSERT INTO services(name,category,description,duration,price,active) VALUES(?,?,?,?,?,?)",
            (p.name, p.category, p.description, p.duration, p.price, int(p.active)),
        ).lastrowid
        return {"id": sid}


@app.put("/api/services/{sid}")
def edit_service(sid: int, p: Service, u=Depends(admin)):
    with db(True) as c:
        if not c.execute(
            "UPDATE services SET name=?,category=?,description=?,duration=?,price=?,active=? WHERE id=?",
            (p.name, p.category, p.description, p.duration, p.price, int(p.active), sid),
        ).rowcount:
            fail(404, "الخدمة غير موجودة")
        return {"ok": True}


class Settings(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=254)
    phone: str = Field(max_length=40)
    timezone: str = Field(max_length=80)
    currency: str = Field(pattern="^(SAR|EUR|USD|AED)$")
    open_time: str
    close_time: str
    days: str
    reminder_hours: int = Field(ge=1, le=168)


@app.put("/api/settings")
def settings(p: Settings, u=Depends(admin)):
    try:
        ZoneInfo(p.timezone)
        a = dt_time.fromisoformat(p.open_time)
        b = dt_time.fromisoformat(p.close_time)
        assert (
            re.fullmatch(r"\d{2}:\d{2}", p.open_time)
            and re.fullmatch(r"\d{2}:\d{2}", p.close_time)
            and a < b
            and set(p.days.split(",")) <= set("0123456")
            and p.days
        )
    except Exception:
        fail(422, "ساعات العمل أو المنطقة الزمنية غير صالحة")
    with db(True) as c:
        c.execute(
            "UPDATE settings SET name=?,email=?,phone=?,timezone=?,currency=?,open_time=?,close_time=?,days=?,reminder_hours=? WHERE id=1",
            (
                p.name,
                email_valid(p.email),
                p.phone,
                p.timezone,
                p.currency,
                p.open_time,
                p.close_time,
                p.days,
                p.reminder_hours,
            ),
        )
        return {"ok": True}


@app.get("/api/admin/audit")
def audit_list(u=Depends(admin)):
    with db() as c:
        return rows(
            c,
            "SELECT a.*,u.name actor FROM audit_log a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 100",
        )


@app.get("/api/health")
def health():
    with db() as c:
        c.execute("SELECT 1")
        return {"status": "ok", "database": "sqlite"}


@app.get("/")
def home():
    return FileResponse(ROOT / "frontend" / "index.html")


app.mount("/assets", StaticFiles(directory=ROOT / "frontend"), name="assets")
