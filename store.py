"""SQLite persistence. All accounting mutations run synchronously on the PBX event loop."""

from datetime import datetime, timedelta
import os, hashlib, hmac, ipaddress, json, re, secrets, sqlite3, time
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path
from routing import KEY, PREFIX, split_target, permitted_ip

KINDS = "extension trunk did rate forward queue ivr room campaign lead dnc froute fgroup ingress".split()
LANGS = "en es fr de ja pt it zh hi ko ar ru nl pl id tr vi".split()
DIAL = r"(?:[0-9]{2,16}|\+[1-9][0-9]{5,14})"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def window(rule, at=None):
    d = (
        datetime.fromtimestamp(at, ZoneInfo(rule.get("zone", "UTC")))
        if at is not None
        else datetime.now(ZoneInfo(rule.get("zone", "UTC")))
    )
    start = rule.get("start", 0) * 60 + rule.get("start_min", 0)
    end = rule.get("end", 24) * 60 + rule.get("end_min", 0)
    minute = d.hour * 60 + d.minute
    if end <= start and minute < end:
        d -= timedelta(days=1)
    inside = start <= minute < end if start < end else minute >= start or minute < end
    return str(d.isoweekday()) in rule.get("days", "1234567") and inside


def due_time(val):
    if not val:
        return 0
    try:
        d = datetime.fromisoformat(val.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=ZoneInfo("UTC"))
        return int(d.timestamp())
    except (ValueError, OverflowError, OSError):
        raise ValueError("Invalid callback time") from None


def money(value):
    try:
        n = Decimal(str(value))
        require(
            n.is_finite() and abs(n) <= 100000 and n.as_tuple().exponent >= -6,
            "Invalid amount (up to six decimals)",
        )
        return int(n * 1000000)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid amount") from None


def password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    )


def verify(pw, saved):
    return hmac.compare_digest(password(pw, saved.split(":")[0]), saved)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def uid():
    return secrets.token_hex(10)


def now():
    return int(time.time())


def public(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


class Store:
    def __init__(self, path, admin=""):
        self.dir = Path(path)
        self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.dir / "relay.db")
        self.conn.row_factory = sqlite3.Row
        self.sql = self.conn.execute
        self.conn.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS auth (id TEXT PRIMARY KEY, hash TEXT);
        CREATE TABLE IF NOT EXISTS tenant (id TEXT PRIMARY KEY,name TEXT, balance INTEGER DEFAULT 0, credit INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS config (tenant TEXT,kind TEXT,id TEXT,data TEXT,PRIMARY KEY(tenant,kind,id));
        CREATE TABLE IF NOT EXISTS logs (seq INTEGER PRIMARY KEY,tenant TEXT,kind TEXT,ts INTEGER,data TEXT);
        CREATE INDEX IF NOT EXISTS log_idx ON logs(tenant,kind,seq);
        CREATE TABLE IF NOT EXISTS reserved(id TEXT PRIMARY KEY,tenant TEXT,amount INTEGER);
        """)
        self.first = not self.sql("SELECT 1 FROM auth").fetchone()
        if self.first:
            require(12 <= len(admin) <= 256, "Set a password of 12 or more characters")
            with self.conn:
                self.sql("INSERT INTO auth VALUES ('admin',?)", (password(admin),))
                self.tenant("main", "Main office", 0)
                self.save("main", "room", {"id": "700", "name": "Team conference"})
        self.admin = self.sql("SELECT hash FROM auth").fetchone()[0]
        with self.conn:
            for row in self.sql("SELECT * FROM reserved").fetchall():
                self.log(
                    row["tenant"],
                    "audit",
                    {
                        "event": "Interrupted call • reservation released for review",
                        "id": row["id"],
                        "amount": row["amount"],
                    },
                )
            self.sql("DELETE FROM reserved")

    def tenant(self, t, name, credit):
        require(
            re.fullmatch("[a-z][a-z0-9-]{0,30}", t)
            and 0 < len(name) < 60
            and credit >= 0,
            "Invalid workspace or credit",
        )
        self.sql(
            "INSERT INTO tenant(id,name,credit) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,credit=excluded.credit",
            (t, name, credit),
        )

    def tenants(self):
        return [
            dict(r)
            for r in self.sql(
                "SELECT *,coalesce((select sum(amount) from reserved where tenant=tenant.id),0) AS held FROM tenant ORDER BY rowid"
            )
        ]

    def realm(self, t):
        return t + ".relay"

    def get(self, t, k, i):
        r = self.sql(
            "SELECT data FROM config WHERE tenant=? AND kind=? AND id=?", (t, k, i)
        ).fetchone()
        return json.loads(r[0]) if r else None

    def rows(self, t, k):
        return [
            json.loads(r[0])
            for r in self.sql(
                "SELECT data FROM config WHERE tenant=? AND kind=? ORDER BY id", (t, k)
            )
        ]

    def log(self, t, k, data):
        self.sql(
            "INSERT INTO logs(tenant,kind,ts,data) VALUES(?,?,?,?)",
            (t, k, now(), json.dumps(data)),
        )

    def logs(self, t, k, n=500):
        return [
            {**json.loads(r["data"]), "ts": r["ts"], "seq": r["seq"]}
            for r in self.sql(
                "SELECT * FROM logs WHERE tenant=? AND kind=? ORDER BY seq DESC LIMIT ?",
                (t, k, n),
            )
        ]

    def save(self, t, k, x, edit=False):
        require(k in KINDS, "Unknown resource")

        def s(key, default="", size=90):
            a = x.get(key, default)
            if key == "notes" and isinstance(a, str):
                a = " ".join(a.splitlines())
            require(
                isinstance(a, str)
                and len(a) <= size
                and not re.search(r"[\x00-\x1f]", a),
                "Check " + key,
            )
            return a.strip()

        def num(key, default, lo, hi):
            n = int(x.get(key, default))
            require(lo <= n <= hi, "Check " + key)
            return n

        def dial(key, optional=False):
            a = s(key)
            require((optional and not a) or re.fullmatch(DIAL, a), "Check " + key)
            return a

        def destination(key, optional=False):
            a = s(key)
            ref = split_target(a)
            require((optional and not a) or re.fullmatch(DIAL, a) or
                    (ref and self.get(t, *ref)), "Check " + key)
            return a

        def flag(key, default=False):
            return x.get(key, default) is True

        i = s("id") or (uid() if k == "lead" else "")
        pat = {
            "extension": r"\d{2,8}",
            "queue": r"\d{2,8}",
            "room": r"\d{2,8}",
            "ivr": r"\d{2,8}",
            "rate": r"\+[1-9]\d{0,13}",
            "lead": r"[a-zA-Z0-9_-]{1,40}",
            "trunk": r"[a-zA-Z0-9_-]{1,40}",
            "campaign": r"[a-zA-Z0-9_-]{1,40}",
            "froute": KEY, "fgroup": KEY, "ingress": KEY,
        }.get(k, DIAL)
        require(re.fullmatch(pat, i, flags=re.ASCII), "Check the number or identifier")
        old = self.get(t, k, i)
        require(bool(old) == edit, "ID already exists" if old else "Record not found")
        if k in ["queue", "room", "ivr", "extension"]:
            require(
                not any(
                    self.get(t, other, i)
                    for other in ["queue", "room", "ivr", "extension"]
                    if k != other
                ),
                "This short number is in use",
            )
        a = dict(id=i, name=s("name") or i, enabled=flag("enabled", True))
        if k == "extension":
            lang = s("lang", "en")
            require(lang in LANGS, "Invalid language")
            a.update(
                lang=lang,
                outbound=flag("outbound"),
                mailbox=flag("mailbox", True),
                dnd=flag("dnd"),
                record=flag("record"),
                timeout=num("timeout", 22, 5, 90),
            )
            pw = x.get("password")
            if pw:
                require(
                    isinstance(pw, str)
                    and 12 <= len(pw) <= 128
                    and pw.isascii()
                    and pw.isprintable(),
                    "Use 12–128 printable ASCII characters",
                )
                a.update(
                    _pw=password(pw), _ha=digest(i + ":" + self.realm(t) + ":" + pw)
                )
                if os.getenv("RELAY_LEGACY_MD5") == "1":
                    a["_md5"] = hashlib.md5(
                        (i + ":" + self.realm(t) + ":" + pw).encode()
                    ).hexdigest()
            else:
                require(old, "Set a SIP password first")
                a.update(_pw=old["_pw"], _ha=old["_ha"], _md5=old.get("_md5", ""))
        if k == "trunk":
            host = str(ipaddress.IPv4Address(s("host")))
            require(
                not ipaddress.ip_address(host).is_multicast
                and not ipaddress.ip_address(host).is_unspecified,
                "Check host",
            )
            a.update(
                host=host,
                port=num("port", 5060, 1024, 65535),
                caller=dial("caller"),
                inbound=flag("inbound"),
                outbound=flag("outbound"),
            )
        if k == "froute":
            host = str(ipaddress.IPv4Address(s("host")))
            require(permitted_ip(host), "Destination IP not in RELAY_FORWARD_NETWORKS")
            price = money(x.get("price", 0))
            require(0 <= price <= 4_000_000_000, "Check forwarding rate")
            user = s("user", "", 64)
            require(not user or re.fullmatch(r"[A-Za-z0-9_.+-]{1,64}", user, flags=re.ASCII), "Check SIP user override")
            a.update(host=host, port=num("port", 5060, 1024, 65535),
                     user=user, caller=dial("caller", True),
                     timeout=num("timeout", 30, 5, 90),
                     limit=num("limit", 10, 1, 128), price=price / 1e6,
                     block=num("block", 60, 1, 60), probe=flag("probe"))
        if k == "fgroup":
            ids = list(dict.fromkeys(v.strip() for v in s("members", "", 1000).split(",") if v.strip()))
            require(1 <= len(ids) <= 20 and all(self.get(t, "froute", v) for v in ids),
                    "Choose 1–20 existing forwarding routes")
            strategy = s("strategy", "priority")
            require(strategy in ("priority", "round-robin"), "Check route strategy")
            a.update(members=",".join(ids), strategy=strategy,
                     limit=num("limit", 20, 1, 128))
        if k == "ingress":
            host = str(ipaddress.IPv4Address(s("host")))
            require(permitted_ip(host), "Source IP not in RELAY_FORWARD_NETWORKS")
            port = num("port", 5060, 1024, 65535)
            prefix = s("prefix")
            require(PREFIX.fullmatch(prefix), "Enter an explicit numeric prefix (at least two digits)")
            target = destination("target")
            require(split_target(target), "Choose a forwarding route or route group")
            for workspace in self.tenants():
                for r in self.rows(workspace["id"], "ingress"):
                    if workspace["id"] == t and r["id"] == i:
                        continue
                    if (r["host"], r["port"]) == (host, port):
                        require(not (prefix.startswith(r["prefix"]) or r["prefix"].startswith(prefix)),
                                "Overlapping ingress prefix for this source")
            a.update(host=host, port=port, prefix=prefix, target=target,
                     limit=num("limit", 20, 1, 128))
        if k == "rate":
            rate = money(x["price"])
            require(
                0 < rate <= 4_000_000_000 and self.get(t, "trunk", s("trunk")),
                "Specify an existing trunk and a positive rate",
            )
            a.update(price=rate / 1e6, trunk=s("trunk"), block=num("block", 60, 1, 60))
        if k == "did":
            require(self.get(t, "trunk", s("trunk")), "Select a trunk")
            for other in self.tenants():
                require(
                    t == other["id"] or not self.get(other["id"], "did", i),
                    "DID already assigned",
                )
            a.update(target=destination("target"), trunk=s("trunk"))
        if k == "forward":
            action = s("when", "always")
            require(
                action in ["always", "busy", "noanswer", "offline", "schedule"],
                "Unknown forwarding condition",
            )
            target = destination("target")
            require(i != target, "Forwarding loop")
            extras = [
                v.strip() for v in s("alternates", "", 250).split(",") if v.strip()
            ]
            require(
                len(extras) <= 7
                and len(set([i, target, *extras])) == 2 + len(extras)
                and all(re.fullmatch(DIAL, v) for v in extras),
                "Use up to seven distinct backup numbers",
            )
            strategy = s("strategy", "ordered")
            require(
                strategy in ("ordered", "simultaneous", "round-robin"),
                "Select a ring mode",
            )
            if extras:
                require(
                    all(self.get(t, "extension", v) for v in [target, *extras]),
                    "Multiple destinations must be internal extensions",
                )
            fallback = destination("fallback", True)
            require(
                not fallback
                or split_target(target)
                or target.startswith("+")
                or self.get(t, "extension", target),
                "For a queue, IVR or room, configure the fallback on that destination",
            )
            require(
                not fallback or fallback not in [i, target, *extras], "Check fallback"
            )
            require(
                not self.get(t, "did", i) or action in ("always", "schedule"),
                "Use always or schedule on an incoming number",
            )
            a.update(
                when=action,
                target=target,
                alternates=",".join(extras),
                strategy=strategy,
                timeout=num("timeout", 20, 5, 90),
                fallback=fallback,
                closed=destination("closed", True),
            )
            require(a["closed"] != i, "Check closed destination")
        if k in ("campaign", "forward"):
            tz = s("zone", "UTC")
            try:
                ZoneInfo(tz)
            except (ValueError, ZoneInfoNotFoundError):
                raise ValueError("Invalid time zone") from None
            days = s("days", "1234567")
            require(re.fullmatch("[1-7]{1,7}", days), "Weekdays must use 1–7")
            a.update(
                zone=tz,
                start=num("start", 9 if k == "forward" else 0, 0, 23),
                start_min=num("start_min", 0, 0, 59),
                end_min=num("end_min", 0, 0, 59),
                end=num("end", 18 if k == "forward" else 24, 0, 24),
                days=days,
            )
            require(a["end"] < 24 or not a["end_min"], "Use 00 minutes at 24:00")
        if k == "queue":
            members = list(
                dict.fromkeys(v.strip() for v in s("members", "", 500).split(","))
            )
            require(
                0 < len(members) <= 40
                and all(self.get(t, "extension", j) for j in members),
                "List existing extensions separated by commas",
            )
            mode = s("mode", "round-robin")
            require(
                mode in ["round-robin", "ordered", "simultaneous", "longest-idle"], "Unknown strategy"
            )
            a.update(
                members=",".join(members),
                mode=mode,
                timeout=num("timeout", 45, 5, 300),
                fallback=dial("fallback", True),
            )
        if k == "ivr":
            opts = s("options", "", 350).replace(" ", "").split(",")
            require(
                all(re.fullmatch("[0-9]=" + DIAL, p) for p in opts),
                "Use digit=number pairs",
            )
            require(len(set(p[0] for p in opts)) == len(opts), "Duplicate IVR digit")
            a.update(
                options=",".join(opts),
                fallback=dial("fallback", True),
                prompt=bool(old and old.get("prompt")),
            )
        if k == "campaign":
            mode = s("mode", "preview")
            require(
                mode in ["preview", "manual", "progressive", "inbound"],
                "Invalid dial mode",
            )
            a.update(
                notes=s("notes", "", 500),
                mode=mode,
                wrap=num("wrap", 10, 0, 600),
                retry=num("retry", 0, 0, 1440),
                attempts=num("attempts", 3, 1, 20),
            )
        if k == "lead":
            require(self.get(t, "campaign", s("campaign")), "Select a campaign")
            status = s("status", "New")
            require(
                status
                in [
                    "New",
                    "Callback",
                    "Connected",
                    "No answer",
                    "Do not call",
                    "Closed",
                    "Busy",
                    "Sale",
                    "Not interested",
                    "Answering machine",
                    "Wrong number",
                    "Wrap-up",
                ],
                "Invalid disposition",
            )
            a.update(
                number=dial("number"),
                campaign=s("campaign"),
                consent=flag("consent"),
                status=status,
                notes=s("notes", "", 500),
                due=s("due"),
                owner=s("owner", "", 254),
                tries=(old or {}).get("tries", 0),
            )
            if a["due"]:
                due_time(a["due"])
            if status == "Callback":
                require(a["due"], "Choose callback time")
            if status == "Do not call" and not self.get(t, "dnc", a["number"]):
                self.save(t, "dnc", dict(id=a["number"], name="Lead opt-out"))
        self.put(t, k, a)
        return public(a)

    def put(self, t, k, a):
        self.sql(
            "INSERT OR REPLACE INTO config VALUES(?,?,?,?)",
            (t, k, a["id"], json.dumps(a)),
        )

    def reserve(self, t, key, amount):
        with self.conn:
            row = next(r for r in self.tenants() if r["id"] == t)
            available = row["balance"] + row["credit"] - row["held"]
            require(available >= amount, "Insufficient available credit")
            self.sql("INSERT INTO reserved VALUES(?,?,?)", (key, t, amount))

    def settle(self, t, key, charge, record):
        with self.conn:
            self.sql("DELETE FROM reserved WHERE id=? AND tenant=?", (key, t))
            if charge:
                self.adjust(t, -charge, "Call " + key)
            self.log(t, "cdr", record)

    def adjust(self, t, amount, note):
        require(amount and 0 < len(note) <= 120, "Provide the amount and reason")
        self.sql("UPDATE tenant SET balance=balance+? WHERE id=?", (amount, t))
        self.log(
            t,
            "ledger",
            dict(
                amount=amount,
                note=note,
                balance=self.sql(
                    "SELECT balance FROM tenant WHERE id=?", (t,)
                ).fetchone()[0],
            ),
        )
