"""Workspace membership, delegated access and email challenges."""

import asyncio, hashlib, hmac, os, re, secrets, smtplib, ssl
from email.message import EmailMessage
from aiohttp import web
from store import KINDS, now, require, password, public, uid, verify
from routing import split_target

SCOPES = {
    "numbers": ("extension", "did"),
    "campaigns": ("campaign",),
    "queues": ("queue",),
    "routes": ("froute",),
    "route_groups": ("fgroup",),
}
MODULES = set(KINDS) | {
    "users",
    "billing",
    "live",
    "history",
    "overview",
    "audit",
    "phone",
    "manual",
    "dialer",
    "interpret",
    "recordings",
    "export",
    "allcalls",
    "control",
    "external",
}
ALL = (
    MODULES
    | {k + ".write" for k in KINDS + ["users", "billing"]}
    | {k + ".delete" for k in KINDS}
    | {k + ".create" for k in KINDS}
)
ROOT = dict(
    id="admin",
    name="Administrator",
    enabled=True,
    grants=sorted(ALL),
    line="",
    **{k: ["*"] for k in SCOPES},
)


def permit(ok):
    if not ok:
        raise web.HTTPForbidden(text="Permission denied")


def allows(a, feature):
    return feature in a["grants"]


def scoped(a, k, i):
    scope = {
        "extension": "numbers",
        "did": "numbers",
        "forward": "numbers",
        "campaign": "campaigns",
        "lead": "campaigns",
        "queue": "queues",
        "froute": "routes",
        "fgroup": "route_groups",
    }.get(k)
    return not scope or "*" in a.get(scope, []) or i in a.get(scope, [])


def route_access(a, target):
    ref = split_target(target)
    return not ref or scoped(a, *ref)


def covers(parent, child):
    return set(child["grants"]) <= set(parent["grants"]) and all(
        "*" in parent.get(k, []) or set(child.get(k, [])) <= set(parent.get(k, [])) for k in SCOPES
    )


def member(db, t, email):
    if email == "admin":
        return ROOT
    a = db.get(t, "member", email)
    if not a or not a["enabled"]:
        return None
    if a["owner"] != "admin":
        parent = db.get(t, "member", a["owner"])
        if (
            not parent
            or not parent["enabled"]
            or not allows(parent, "users.write")
            or not covers(parent, a)
        ):
            return None
    return {**a, **{k: a.get(k, []) for k in SCOPES}}


def available(db, t, a):
    return {
        k: sorted(
            set(
                x["id"]
                for kind in kinds
                for x in db.rows(t, kind)
                if scoped(a, kind, x["id"])
            )
        )
        for k, kinds in SCOPES.items()
    }


def members(db, t, a):
    return (
        [
            public({**x, **{k: x.get(k, []) for k in SCOPES}})
            for x in db.rows(t, "member")
            if a["id"] == "admin" or x["owner"] == a["id"]
        ]
        if allows(a, "users")
        else []
    )


def save_member(db, t, a, x):
    permit(allows(a, "users.write"))
    email = x["id"].strip().lower()
    require(
        len(email) <= 254
        and re.fullmatch(r"[a-z0-9_+.%'-]+@[a-z0-9.-]+\.[a-z]{2,63}", email),
        "Enter a valid email address",
    )
    old = db.get(t, "member", email)
    require(bool(old) == bool(x.get("edit")), "Account already exists or is missing")
    root = a["id"] == "admin"
    permit(
        root
        or (
            a["id"] != email and (not old or old["owner"] == a["id"] and covers(a, old))
        )
    )
    grants = x.get("grants", [])
    require(isinstance(grants, list) and set(grants) <= ALL, "Unknown permission")
    grants = set(grants)
    for k in list(grants):
        if "." in k:
            grants.add(k.split(".")[0])
    if grants & {"dialer", "manual"}:
        grants.add("phone")
    if "export" in grants:
        grants.add("history")
    if "control" in grants:
        grants.update(["live", "allcalls"])
    permit(root or not (grants & {"users", "users.write"}))
    # Trunk addresses and route definitions remain root-admin controlled.
    grants -= {k for k in grants if k.split(".")[0] in ("froute", "fgroup", "ingress")}

    name = x["name"].strip()
    require(0 < len(name) <= 70 and name.isprintable(), "Check name")
    line = x.get("line", "")
    row = dict(
        id=email,
        name=name,
        owner=old["owner"] if old else a["id"],
        grants=sorted(grants),
        line=line,
        enabled=x.get("enabled", True) is True,
        otp=x.get("otp") is True,
        verified=bool(old and old.get("verified")),
        _revision=uid(),
    )
    opts = available(db, t, a)
    for k in SCOPES:
        ids = x.get(k, [])
        require(
            isinstance(ids, list) and (ids == ["*"] or set(ids) <= set(opts[k])),
            "Check assigned " + k,
        )
        row[k] = sorted(set(ids))
    permit(covers(a, row))
    require(
        not line or (scoped(row, "extension", line) and db.get(t, "extension", line)),
        "Assign the phone extension under Numbers",
    )
    require(line or "phone" not in grants, "Choose a WebRTC extension")
    if row["otp"] and not (old and old["otp"]):
        require(smtp_ready(db), "Configure SMTP before requiring email codes")
    pw = x.get("password", "")
    if pw:
        require(
            isinstance(pw, str) and 12 <= len(pw) <= 256,
            "Use a password of 12–256 characters",
        )
        row["_pw"] = password(pw)
    else:
        require(old, "Set the initial password")
        row["_pw"] = old["_pw"]
    db.put(t, "member", row)
    return public(row)


def smtp_config(db):
    if os.getenv("RELAY_SMTP_HOST"):
        secure = os.getenv("RELAY_SMTP_SECURITY", "starttls")
        return dict(
            host=os.environ["RELAY_SMTP_HOST"],
            port=os.getenv("RELAY_SMTP_PORT", "465" if secure == "ssl" else "587"),
            sender=os.getenv("RELAY_SMTP_FROM", ""),
            login=os.getenv("RELAY_SMTP_USER", ""),
            security=secure,
            _secret=os.getenv("RELAY_SMTP_PASSWORD", ""),
            managed=True,
        )
    return db.get("main", "smtp", "delivery") or {}


def smtp_ready(db):
    cfg = smtp_config(db)
    return bool(
        cfg.get("host")
        and cfg.get("sender")
        and cfg.get("security") in ("starttls", "ssl")
        and (not cfg.get("login") or cfg.get("_secret"))
    )


def configure_smtp(db, x):
    cfg = smtp_config(db)
    require(not cfg.get("managed"), "SMTP is managed by the service environment")
    host = x["host"].strip().lower()
    login = x.get("login", "").strip()
    sender = x["sender"].strip()
    security = x["security"]
    port = int(x["port"])
    require(
        1 <= port <= 65535 and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}", host),
        "Check SMTP host and port",
    )
    require(security in ("starttls", "ssl"), "TLS required")
    require(
        re.fullmatch(r"[a-zA-Z0-9_.%+-]+@[a-zA-Z0-9.-]+", sender)
        and len(sender) <= 254,
        "Check sender address",
    )
    require(login.isprintable() and len(login) <= 254, "Check SMTP login")
    secret = x.get("password", "")
    if (
        not secret
        and login
        and (host, port, security, login)
        == tuple(cfg.get(k) for k in ("host", "port", "security", "login"))
    ):
        secret = cfg.get("_secret", "")
    require(
        isinstance(secret, str) and len(secret) <= 1024 and (not login or secret),
        "Re-enter the SMTP password if changing the connection",
    )
    db.put(
        "main",
        "smtp",
        dict(
            id="delivery",
            host=host,
            port=port,
            sender=sender,
            login=login,
            security=security,
            _secret=secret if login else "",
        ),
    )


def send_code(cfg, email, code):
    msg = EmailMessage()
    msg["To"] = email
    msg["From"] = cfg["sender"]
    msg["Subject"] = "Relay PBX sign-in code"
    msg.set_content(
        f"Your sign-in code is {code}. It expires in five minutes. If you didn't request it, contact your administrator."
    )
    ctx = ssl.create_default_context()
    direct = cfg["security"] == "ssl"
    host = cfg["host"]
    port = int(cfg["port"])
    with (
        smtplib.SMTP_SSL(host, port, timeout=12, context=ctx)
        if direct
        else smtplib.SMTP(host, port, timeout=12)
    ) as conn:
        if not direct:
            conn.starttls(context=ctx)
        if cfg["login"]:
            conn.login(cfg["login"], cfg["_secret"])
        conn.send_message(msg)


class Auth:
    def __init__(self, db):
        self.db = db
        self.pending = {}
        self.attempts = {}
        self.secret = secrets.token_bytes(32)
        self.pool = asyncio.Semaphore(3)

    def check_rate(self, key, limit, ttl=60):
        tick = now()
        self.attempts = {k: v for k, v in self.attempts.items() if v[0] > tick}
        end, n = self.attempts.get(key, (tick + ttl, 0))
        if n >= limit:
            raise web.HTTPTooManyRequests(text="Too many attempts. Try again later.")
        self.attempts[key] = (end, n + 1)

    def mac(self, ticket, code):
        return hmac.new(self.secret, (ticket + code).encode(), hashlib.sha256).digest()

    async def login(self, x, ip):
        self.check_rate(("ip", ip), 35)
        self.pending = {k: v for k, v in self.pending.items() if v["end"] > now()}
        if "ticket" in x:
            ticket = x["ticket"]
            v = self.pending.get(ticket)
            msg = "Invalid or expired code. Sign in again if needed."
            require(v and v["ip"] == ip, msg)
            v["left"] -= 1
            if v["left"] <= 0:
                self.pending.pop(ticket, None)
            require(
                hmac.compare_digest(v["mac"], self.mac(ticket, str(x.get("code", "")))),
                msg,
            )
            self.pending.pop(ticket, None)
            user, t = v["user"], v["t"]
            a = member(self.db, t, user)
            require(a and a["_revision"] == v["revision"], msg)
            a["verified"] = True
            with self.db.conn:
                self.db.put(t, "member", a)
            return user, t, None
        user = x.get("user", "").strip().lower()
        t = "main" if user == "admin" else x.get("tenant", "main")
        pw = x.get("password", "")
        require(
            isinstance(pw, str)
            and 0 < len(pw) <= 256
            and len(user) <= 254
            and isinstance(t, str)
            and len(t) <= 31,
            "Check credentials",
        )
        key = ("acct", t, user)
        self.check_rate(key, 8)
        a = member(self.db, t, user)
        async with self.pool:
            ok = await asyncio.to_thread(
                verify, pw, (a or {}).get("_pw", self.db.admin)
            )
        require(
            ok and a and a == member(self.db, t, user),
            "Check workspace and credentials",
        )
        self.attempts.pop(key, None)
        if not a.get("otp"):
            return user, t, None
        require(
            smtp_ready(self.db),
            "Email verification is unavailable. Contact your administrator.",
        )
        self.check_rate(("mail", t, user), 1, 45)
        self.pending = {
            k: v for k, v in self.pending.items() if (v["t"], v["user"]) != (t, user)
        }
        code = f"{secrets.randbelow(1000000):06}"
        ticket = secrets.token_urlsafe(32)
        try:
            await asyncio.to_thread(send_code, smtp_config(self.db), user, code)
        except Exception:
            raise ValueError("Email delivery failed. Check SMTP settings.") from None
        require(a == member(self.db, t, user), "Account changed. Sign in again.")
        self.pending[ticket] = dict(
            t=t,
            user=user,
            ip=ip,
            end=now() + 300,
            left=5,
            mac=self.mac(ticket, code),
            revision=a["_revision"],
        )
        return user, t, ticket
