"""Customer-owned inbound campaigns and prepaid service accounts."""

import os, re, uuid, json, hashlib, hmac, random
from datetime import datetime
from urllib.parse import urlsplit
import aiohttp
from store import now, require, money, uid, window, ZoneInfo, ZoneInfoNotFoundError
from access import permit, member


def balance(db, t, user, amount, note):
    row = db.get(t, "customer", user)
    require(
        row and amount and len(note.strip()) in range(1, 121),
        "Check account, amount and reason",
    )
    row["balance"] += amount
    require(row["balance"] >= 0, "Insufficient balance")
    db.put(t, "customer", row)
    db.log(
        t,
        "customer-ledger",
        dict(user=user, amount=amount, note=note, balance=row["balance"]),
    )


def assigned(db, t, x):
    user = x["user"]
    a = member(db, t, user)
    require(
        a
        and user != "admin"
        and a["owner"] == "admin"
        and not a["line"]
        and all(
            g.split(".")[0] in ("forward", "history", "external", "export", "portal")
            for g in a["grants"]
        ),
        "Choose an admin-created forwarding-only account with no phone line",
    )
    old = db.get(t, "customer", user) or dict(id=user, balance=0)
    for k, kind in (
        ("numbers", "did"),
        ("routes", "froute"),
        ("route_groups", "fgroup"),
    ):
        ids = x.get(k, [])
        require(
            isinstance(ids, list)
            and len(ids) <= 500
            and all(isinstance(i, str) and db.get(t, kind, i) for i in ids),
            "Invalid " + k,
        )
        a[k] = sorted(set(ids))
    for row in db.rows(t, "customer"):
        if row["id"] != user:
            require(
                not set(row["numbers"]).intersection(a["numbers"]),
                "Number already assigned to another customer",
            )
    for n in set(old.get("numbers", [])) - set(a["numbers"]):
        db.sql("DELETE FROM config WHERE tenant=? AND kind='binding' AND id=?", (t, n))
    a["_revision"] = uid()
    db.put(t, "member", a)
    db.put(t, "customer", dict(old, numbers=a["numbers"]))


def edit(db, t, user, x):
    k = x["kind"]
    require(
        k in ("target", "flow", "link", "buyer", "vendor", "block", "binding"),
        "Unknown record type",
    )
    i = x.get("id") or uid()
    old = db.get(t, k, i)
    permit(not old or old["user"] == user)
    if k == "binding":
        permit(i in db.get(t, "customer", user)["numbers"])
    else:
        require(old or not x.get("id"), "Unknown ID")

    def ref(key, kind, optional=False):
        v = x.get(key, "")
        if optional and not v:
            return ""
        r = db.get(t, kind, v)
        require(r and r["user"] == user, "Select your own " + kind)
        return v

    def num(key, default, low, high):
        n = int(x.get(key, default))
        require(low <= n <= high, "Check " + key)
        return n

    row = dict(id=i, user=user, enabled=x.get("enabled", True) is True)
    if k in ("target", "flow", "buyer", "vendor"):
        name = x["name"].strip()
        require(0 < len(name) <= 80 and name.isprintable(), "Check name")
        row.update(name=name)
    if k == "target":
        a = member(db, t, user)
        route = x["route"]
        permit(
            route
            in ["route:" + v for v in a["routes"]]
            + ["group:" + v for v in a["route_groups"]]
        )
        dest = x["destination"].strip()
        if dest.startswith("sip:"):
            require(
                route.startswith("route:") and dest.count("@") == 1,
                "Choose one matching IP route for a SIP URI",
            )
            peer = db.get(t, "froute", route[6:])
            dest, host = dest[4:].split("@")
            require(
                host == peer["host"] + ":" + str(peer["port"])
                or (peer["port"] == 5060 and host == peer["host"]),
                "URI must match your assigned IP and port",
            )
        require(
            re.fullmatch(r"[A-Za-z0-9_.+\-]{1,64}", dest),
            "Enter a number or SIP username on your assigned route",
        )
        if route.startswith("route:"):
            gateway = db.get(t, "froute", route[6:])
            require(
                gateway and (not gateway["user"] or gateway["user"] == dest),
                "Route has a different fixed destination",
            )
        row.update(
            destination=dest,
            route=route,
            buyer=ref("buyer", "buyer", True),
        )
    if k == "flow":
        require(
            x["strategy"] in ("priority", "weighted", "round-robin", "least-busy"),
            "Unknown strategy",
        )
        duplicate = x.get("duplicate", "normal")
        require(
            duplicate in ("normal", "same", "different"), "Invalid duplicate policy"
        )
        row.update(strategy=x["strategy"], duplicate=duplicate)
    if k == "binding":
        row.update(flow=ref("flow", "flow", True), vendor=ref("vendor", "vendor", True))
    if k == "block":
        require(re.fullmatch(r"\+?[0-9]{2,16}", x["caller"]), "Check caller number")
        row.update(caller=x["caller"])
    if k == "link":
        flow, target = ref("flow", "flow"), ref("target", "target")
        require(
            not any(
                v["id"] != i and v["flow"] == flow and v["target"] == target
                for v in db.rows(t, k)
            ),
            "Already linked",
        )
        zone = x.get("zone", "UTC")
        try:
            ZoneInfo(zone)
        except ZoneInfoNotFoundError:
            raise ValueError("Unknown time zone")
        prefix = x.get("prefix", "")
        require(re.fullmatch(r"(?:\+?[0-9]{1,16})?", prefix), "Invalid caller prefix")
        days = x.get("days", "1234567")
        require(re.fullmatch("[1-7]{1,7}", days), "Use weekdays 1–7")
        payout = money(x.get("payout", 0))
        require(payout >= 0, "Invalid payout")
        row.update(
            flow=flow,
            target=target,
            zone=zone,
            days=days,
            prefix=prefix,
            payout=payout,
            ring=num("ring", 40, 5, 90),
            maximum=num("maximum", 0, 0, 14400),
            pause=num("pause", 0, 0, 4102444800),
            priority=num("priority", 1, 1, 999),
            weight=num("weight", 1, 1, 999),
            concurrent=num("concurrent", 0, 0, 128),
            daily=num("daily", 0, 0, 1000000),
            monthly=num("monthly", 0, 0, 30000000),
            start=num("start", 0, 0, 23),
            end=num("end", 24, 0, 24),
        )
    db.put(t, k, row)
    return dict(id=i)


def eligible(db, t, user):
    a = member(db, t, user)
    if not a:
        return []
    return [
        dict(id=prefix + i, name=r["name"])
        for scope, kind, prefix in (
            ("routes", "froute", "route:"),
            ("route_groups", "fgroup", "group:"),
        )
        for i in a[scope]
        if (r := db.get(t, kind, i)) and r["enabled"]
    ]


async def dispatch(call, user):
    db, t = call.db, call.t
    call.customer = user
    binding = db.get(t, "binding", call.dest)
    if (
        not member(db, t, user)
        or not binding
        or binding["user"] != user
        or not binding["enabled"]
    ):
        return "Suspended"
    if any(
        b["user"] == user and b["enabled"] and b["caller"] == call.a.who
        for b in db.rows(t, "block")
    ):
        return "Blocked"
    f = db.get(t, "flow", binding["flow"])
    if not f or not f["enabled"] or f["user"] != user:
        return "Unassigned"
    call.flow = f["name"]
    call.vendor = binding["vendor"]
    links = [
        r
        for r in db.rows(t, "link")
        if r["flow"] == f["id"] and r["user"] == user and r["enabled"]
    ]
    links.sort(key=lambda r: r["priority"])
    key = (t, "flow", f["id"])
    if links and f["strategy"] == "round-robin":
        pos = call.pbx.cursor[key] % len(links)
        call.pbx.cursor[key] += 1
        links = links[pos:] + links[:pos]
    if f["strategy"] == "weighted":
        links.sort(key=lambda r: random.expovariate(r["weight"]))
    if f["strategy"] == "least-busy":
        links.sort(
            key=lambda r: len(call.pbx.route_calls.get((t, "link", r["id"]), ()))
        )
    repeat = db.get(t, "repeat", json.dumps([user, f["id"], call.a.who]))
    if repeat and f["duplicate"] != "normal":

        def same(link):
            target = db.get(t, "target", link["target"])
            return (target["buyer"] or target["id"]) == repeat["buyer"]

        if f["duplicate"] == "same":
            links.sort(key=lambda link: not same(link))
        else:
            links = [link for link in links if not same(link)]
    last = "Unavailable"
    for link in links:
        if call.stopped.is_set():
            break
        if link["pause"] and now() >= link["pause"]:
            continue
        if not window(link) or not call.a.who.startswith(link["prefix"]):
            continue
        target = db.get(t, "target", link["target"])
        if not target or target["user"] != user or not target["enabled"]:
            continue
        if target["buyer"] and not db.get(t, "buyer", target["buyer"])["enabled"]:
            continue
        if target["route"] not in [v["id"] for v in eligible(db, t, user)]:
            continue
        slot = (t, "link", link["id"])
        if not call.pbx.take_slot(slot, call, link["concurrent"] or 128):
            continue
        try:
            day = datetime.now(ZoneInfo(link["zone"])).date().isoformat()
            counts = db.get(t, "usage", link["id"]) or {}
            daily = counts.get("daily", 0) if counts.get("date") == day else 0
            monthly = (
                counts.get("monthly", 0) if counts.get("date", "")[:7] == day[:7] else 0
            )
            if (link["daily"] and daily >= link["daily"]) or (
                link["monthly"] and monthly >= link["monthly"]
            ):
                continue
            with db.conn:
                db.put(
                    t,
                    "usage",
                    dict(id=link["id"], date=day, daily=daily + 1, monthly=monthly + 1),
                )
            call.destination_profile = dict(
                target, ring=link["ring"], maximum=link["maximum"] or 14400
            )
            call.payout = link["payout"]
            call.repeat = dict(
                id=json.dumps([user, f["id"], call.a.who]),
                buyer=target["buyer"] or target["id"],
            )
            call.attempts.append(target["name"])
            last = await call.ip_route(target["route"])
            if call.connected or call.first or call.stopped.is_set():
                break
        finally:
            call.pbx.free_slot(slot, call)
    return last


def configured():
    return all(
        os.getenv("DV_" + v) for v in ("BASE", "KEY", "SECRET", "STORE", "PAY_HOST")
    )


async def invoice(db, t, user, x):
    require(configured(), "DV.net is not configured")
    amount = money(x["amount"])
    require(
        1000000 <= amount <= 10000000000 and amount % 10000 == 0,
        "Enter $1–10,000 in cents",
    )
    base = os.environ["DV_BASE"].rstrip("/")
    require(urlsplit(base).scheme == "https", "Use HTTPS")
    key = str(uuid.uuid4())
    params = dict(store_external_id=key, currency="USD", amount=f"{amount/1e6:.2f}")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
            async with s.get(
                base + "/api/v1/external/wallet",
                params=params,
                headers={"X-Api-Key": os.environ["DV_KEY"]},
                allow_redirects=False,
            ) as resp:
                require(resp.status == 200, "DV.net rejected request")
                d = (await resp.json())["data"]
    except (aiohttp.ClientError, TimeoutError):
        raise ValueError("Payment gateway unavailable")
    u = urlsplit(d["pay_url"])
    require(
        u.scheme == "https"
        and u.hostname == os.environ["DV_PAY_HOST"]
        and d["store_id"] == os.environ["DV_STORE"]
        and d["store_external_id"] == key
        and d["id"],
        "Check DV.net store and payment host",
    )
    row = dict(
        id=key,
        wallet=d["id"],
        user=user,
        amount=amount,
        url=d["pay_url"],
        status="Pending",
        created=now(),
    )
    with db.conn:
        db.put(t, "invoice", row)
    return row


async def webhook(db, r):
    raw = await r.read()
    permit(
        configured()
        and hmac.compare_digest(
            hashlib.sha256(raw + os.environ["DV_SECRET"].encode()).hexdigest(),
            r.headers.get("X-Sign", ""),
        )
    )
    x = json.loads(raw)
    if x["type"] != "PaymentReceived" or x.get("status") != "completed":
        return
    tx = x["transactions"]
    key = x["wallet"]["store_external_id"]
    require(
        tx["blockchain"] and tx["tx_hash"] and str(tx["bc_uniq_key"]),
        "Missing transaction identity",
    )
    event = json.dumps(
        [tx["blockchain"].lower(), tx["tx_hash"], str(tx["bc_uniq_key"])]
    )
    with db.conn:
        if db.get("_dv", "receipt", event):
            return
        t = next(
            (w["id"] for w in db.tenants() if db.get(w["id"], "invoice", key)), None
        )
        require(t, "Unknown wallet")
        row = db.get(t, "invoice", key)
        require(row["wallet"] == x["wallet"]["id"], "Wallet mismatch")
        exact = money(tx["amount_usd"]) == money(x["amount"]) == row["amount"]
        if exact and row["status"] == "Pending":
            balance(db, t, row["user"], row["amount"], "DV.net " + key)
            row["status"] = "Paid"
        else:
            db.log(
                t,
                "audit",
                dict(event="Review DV.net payment", id=key, transaction=event),
            )
            if row["status"] != "Paid":
                row["status"] = "Review"
        db.put(t, "invoice", row)
        db.put("_dv", "receipt", dict(id=event, invoice=key))


def legacy(a):
    return bool(a and not a.get("line") and "forward.create" in a["grants"] and
                all(g.split(".")[0] in ("forward","external","history","export") for g in a["grants"]))


def view(p, t, user):
    db = p.db
    profile = db.get(t, "customer", user)
    if not profile:
        permit(legacy(member(db,t,user)))
        profile=dict(id=user,numbers=[],balance=0,pending=True)
    data = {
        kind: [v for v in db.rows(t, kind) if v["user"] == user]
        for kind in (
            "target",
            "flow",
            "link",
            "buyer",
            "vendor",
            "binding",
            "invoice",
            "block",
        )
    }
    for i in profile["numbers"]:
        if not any(b["id"] == i for b in data["binding"]):
            data["binding"].append(dict(id=i, enabled=False, flow="", vendor=""))

    def summary(c):
        return {
            k: c.get(k, "")
            for k in (
                "start",
                "src",
                "dest",
                "target",
                "state",
                "reason",
                "seconds",
                "amount",
                "flow",
                "attempts",
                "vendor",
                "payout",
            )
        }

    data.update(
        profile=profile,
        routes=eligible(db, t, user),
        gateway=configured() and not profile.get("pending"),
        live=[
            summary(c.info())
            for c in p.calls.values()
            if c.t == t and c.customer == user
        ],
        calls=[
            summary(json.loads(r[0]))
            for r in db.sql(
                "SELECT data FROM logs WHERE tenant=? AND kind='cdr' AND json_extract(data,'$.customer')=? ORDER BY seq DESC LIMIT 10000",
                (t, user),
            )
        ],
        ledger=[
            dict(json.loads(r[0]), ts=r[1])
            for r in db.sql(
                "SELECT data,ts FROM logs WHERE tenant=? AND kind='customer-ledger' AND json_extract(data,'$.user')=? ORDER BY seq DESC LIMIT 10000",
                (t, user),
            )
        ],
    )
    return data
