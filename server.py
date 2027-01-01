import customer
"""Relay PBX. Run in a private network. Never expose the development listener to the Internet."""

import asyncio, csv, io, os, re, secrets, sys, wave
from pathlib import Path
from aiohttp import web, WSMsgType
from store import Store, require, public, KINDS, now, money
from media import WebLeg, Phone, prompt
from switch import Switch
from access import (
    Auth,
    save_member,
    member,
    members,
    allows,
    scoped,
    permit,
    smtp_ready,
    smtp_config,
    configure_smtp,
    available,
    route_access,
    SCOPES,
    covers,
)
from store import password, verify, uid
from dialer import Desk, groups_for, reserved
from routing import split_target, enabled as forwarding_enabled
from providers import active_profile, profile_view, configure as configure_interpreter

ACCOUNT = web.RequestKey("account", dict)

ROOT = Path(__file__).resolve().parent
BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ROOT
SESSION = web.RequestKey("session", dict)
ADMIN = web.RequestKey("admin", bool)
TENANT = web.RequestKey("t", str)


def json_response(data):
    return web.json_response(data, headers={"Cache-Control": "no-store"})


class Server:
    def __init__(self, pbx):
        self.pbx = pbx
        self.db = pbx.db
        self.sessions = {}
        self.auth = Auth(self.db)
        self.app = web.Application(middlewares=[self.guard], client_max_size=12000000)
        self.app.add_routes(
            [
                web.get("/api/state", self.state),
                web.post("/dv-webhook", self.dv),
                web.post("/api/{action}", self.post),
                web.get("/api/phone", self.ws),
                web.get("/api/audio/{file}", self.audio),
                web.get("/api/export", self.export),
                web.get("/", self.file),
                web.get("/{name}", self.file),
            ]
        )
        self.app.on_startup.append(self.startup)
        self.app.on_shutdown.append(self.shutdown)

    async def startup(self, app):
        await self.pbx.listen()

    async def shutdown(self, app):
        await self.pbx.stop()

    @web.middleware
    async def guard(self, r, handler):
        try:
            if r.method == "POST" or r.path == "/api/phone":
                origin = r.headers.get("Origin", "")
                if origin and origin not in [
                    r.scheme + "://" + r.host,
                    os.getenv("RELAY_ORIGIN", "unset"),
                ]:
                    raise web.HTTPForbidden()
                if r.headers.get("Sec-Fetch-Site") == "cross-site":
                    raise web.HTTPForbidden()
                if r.method == "POST" and r.content_type not in (
                    "application/json",
                    "audio/wav",
                ):
                    raise web.HTTPUnsupportedMediaType()
            if r.path.startswith("/api/") and r.path != "/api/login":
                sid = r.cookies.get("relay", "")
                s = self.sessions.get(sid)
                if not s or now() >= s["expires"]:
                    raise web.HTTPUnauthorized()
                a = member(self.db, s["t"], s["user"])
                if not a or a.get("_revision") != s["rev"]:
                    self.sessions.pop(sid, None)
                    raise web.HTTPUnauthorized()
                if self.db.get(s["t"],"customer",s["user"]):
                    permit(r.path in ("/api/state","/api/customer","/api/password","/api/logout"))
                r[ACCOUNT] = a
                r[SESSION] = s
                r[ADMIN] = s["user"] == "admin"
                r[TENANT] = r.query.get("t", s["t"]) if r[ADMIN] else s["t"]
                require(
                    any(w["id"] == r[TENANT] for w in self.db.tenants()),
                    "Workspace not found",
                )
            res = await handler(r)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
            OverflowError,
            wave.Error,
            EOFError,
        ) as e:
            return web.json_response(
                {"error": str(e)[:180] or "Check entered values"}, status=400
            )
        if not res.prepared:
            res.headers.update(
                {
                    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; media-src 'self' blob:",
                    "X-Content-Type-Options": "nosniff",
                    "Referrer-Policy": "no-referrer",
                    "Cache-Control": "no-store",
                }
            )
        return res

    async def dv(self,r):
        await customer.webhook(self.db,r)
        return json_response({"success":True})

    async def file(self, r):
        name = r.match_info.get("name", "index.html")
        name = {"agent": "agent.html", "portal": "index.html","forwarding":"customer.html"}.get(name, name)
        if name not in (
            "agent.html","customer.html","customer.js","customer.css",
            "agent.js",
            "portal.js",
            "portal.css",
            "index.html",
            "app.css",
            "app.js",
            "icons.js",
            "inter.woff2",
            "brand.svg",
        ):
            raise web.HTTPNotFound()
        return web.FileResponse(ROOT / "web" / name)

    async def login(self, r, x):
        user, t, ticket = await self.auth.login(x, r.remote)
        if ticket:
            return json_response(dict(ticket=ticket))
        a = member(self.db, t, user)
        self.sessions.pop(r.cookies.get("relay", ""), None)
        await self.close_revoked()
        require(a == member(self.db, t, user), "Account changed. Sign in again.")
        sid = secrets.token_urlsafe(32)
        self.sessions = {k: s for k, s in self.sessions.items() if s["expires"] > now()}
        with self.db.conn:
            self.db.log(t, "audit", dict(event="Signed in", id=user, actor=user))
        self.sessions[sid] = dict(
            user=user, t=t, rev=a.get("_revision"), expires=now() + 28800
        )
        res = json_response(dict(ok=True))
        res.set_cookie(
            "relay",
            sid,
            httponly=True,
            samesite="Strict",
            secure=r.secure or os.getenv("RELAY_ORIGIN", "").startswith("https:"),
            max_age=28800,
        )
        return res

    def cdr(self, r, n=1000):
        a = r[ACCOUNT]
        if not allows(a, "history"):
            return []
        rows = []
        for v in self.db.logs(r[TENANT], "cdr", n):
            own = any(
                num and scoped(a, "extension", num)
                for num in [
                    v["src"] if v["direction"] not in ("inbound", "forwarded") else "",
                    v["dest"] if v["direction"] in ("inbound", "forwarded") else "",
                    v["target"],
                    v["mailbox"],
                ]
            )
            if not (own or allows(a, "allcalls")):
                continue
            if not allows(a, "recordings"):
                v.update(recording="", mailbox="")
            if not allows(a, "billing"):
                v["amount"] = 0
            if not allows(a, "lead"):
                v["lead"] = ""
            rows.append(v)
        return rows

    async def audio(self, r):
        name = r.match_info["file"]
        if not re.fullmatch("[0-9a-f]{20}-(call|mail).wav", name):
            raise web.HTTPNotFound()
        if not any(
            v["recording"] == name or (v["mailbox"] and name == v["id"] + "-mail.wav")
            for v in self.cdr(r, 20000)
        ):
            raise web.HTTPForbidden()
        return web.FileResponse(self.db.dir / name)

    async def export(self, r):
        permit(allows(r[ACCOUNT], "export") and allows(r[ACCOUNT], "history"))
        keys = "id start src dest target direction seconds state reason billsec amount forward_route forward_group ingress".split()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["micro_USD" if k == "amount" else k for k in keys])
        for row in self.cdr(r, 100000):
            w.writerow(
                [
                    (
                        "'" + v
                        if isinstance(v, str) and v.startswith(("+", "-", "=", "@"))
                        else v
                    )
                    for v in (row.get(k, "") for k in keys)
                ]
            )
        return web.Response(
            text=buf.getvalue(),
            content_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=relay-calls.csv"},
        )

    async def state(self, r):
        admin, t, who = r[ADMIN], r[TENANT], r[SESSION]["user"]
        db, p = self.db, self.pbx
        a = r[ACCOUNT]

        if db.get(t,"customer",who):
            return json_response(dict(customer=True,t=t,user=who))

        def can(k):
            return allows(a, k)

        data = {
            k: [
                public(row)
                for row in db.rows(t, k)
                if scoped(a, k, row["campaign"] if k == "lead" else row["id"])
            ]
            if can(k)
            else []
            for k in KINDS
        }
        if can("dialer") and not can("campaign"):
            data["campaign"] = [
                public(x)
                for x in db.rows(t, "campaign")
                if scoped(a, "campaign", x["id"]) and x["enabled"]
            ]
        if can("phone") and not can("extension"):
            data["extension"] = [
                dict(id=x["id"], name=x["name"], enabled=x["enabled"], lang=x["lang"])
                for x in db.rows(t, "extension")
                if x["id"] == a["line"]
            ]
        if can("users.write") or can("forward"):
            options = available(db, t, a)
            options["lines"] = [
                i for i in options["numbers"] if db.get(t, "extension", i)
            ]
            if not can("users.write"):
                options = {k: options[k] for k in ("numbers", "routes", "route_groups")}
        else:
            options = {}
        # Users can select assigned routes/groups without seeing gateway IPs or configuration.
        options["forward_targets"] = [
            dict(id=prefix + ":" + v["id"], name=v["name"])
            for kind, prefix in (("froute", "route"), ("fgroup", "group"))
            for v in db.rows(t, kind)
            if v["enabled"] and scoped(a, kind, v["id"])
        ] if can("forward") or admin else []
        for x in data["froute"]:
            x["health"] = p.route_status(t, x["id"])
            x["active"] = len(p.route_calls.get((t, "route", x["id"]), ()))
        for x in data["fgroup"]:
            x["active"] = len(p.route_calls.get((t, "group", x["id"]), ()))
        for x in data["extension"]:
            x["status"] = p.status(t, x["id"])
            x["device"] = (
                "Browser"
                if (t, x["id"]) in p.phones
                else "SIP"
                if p.sip.get(t, x["id"])
                else ""
            )
        for x in data["queue"]:
            x["waiting"] = len(p.waiting[t, x["id"]])
        for x in data["lead"]:
            x["blocked"] = bool(db.get(t, "dnc", x["number"]))
        calls = []
        for c in p.calls.values():
            if c.t != t:
                continue
            own = any(
                isinstance(leg, WebLeg) and leg.phone.sid == r.cookies.get("relay")
                for leg in (c.a, c.b)
            )
            v = c.info()
            visible = (
                can("allcalls")
                or scoped(a, "extension", v["target"])
                or scoped(
                    a,
                    "extension",
                    v["dest"]
                    if v["direction"] in ("inbound", "forwarded")
                    else v["src"],
                )
            )
            if not (own or (can("live") and visible)):
                continue
            if not can("interpret") or not (own or can("control")):
                v["captions"] = []
            if not can("lead"):
                v["lead"] = ""
            calls.append(dict(v, mine=own))
        ts = db.tenants()
        if not admin:
            ts = [
                v if can("billing") else dict(id=t, name=v["name"])
                for v in ts
                if v["id"] == t
            ]
        watermark = (
            str(
                db.sql(
                    "SELECT coalesce(max(seq),0) FROM logs WHERE tenant=? AND kind='cdr'",
                    (t,),
                ).fetchone()[0]
            )
            + ":"
            + t
            + ":"
            + who
            + a.get("_revision", "")
        )
        history = None if r.query.get("after") == watermark else self.cdr(r, 10000)
        return json_response(
            dict(
                **data,
                watermark=watermark,
                t=t,
                user=who,
                me=public(a),
                members=members(db, t, a),
                options=options,
                smtp=smtp_ready(db) if can("users") else False,
                delivery=public(smtp_config(db)) if admin else {},
                groups={
                    row["id"]: groups_for(db, t, a, row["id"])
                    for row in data["extension"]
                    if can("phone") and (admin or row["id"] == a["line"])
                },
                agentlog=db.logs(t, "agent", 100) if can("audit") else [],
                agents=[
                    dict(
                        line=f.ext,
                        phase=f.desk.phase,
                        campaign=f.desk.campaign,
                        reason=f.desk.reason,
                    )
                    for f in p.phones.values()
                    if f.t == t
                    and hasattr(f, "desk")
                    and can("live")
                    and (scoped(a, "extension", f.ext) or can("allcalls"))
                ],
                tenants=ts,
                realm=db.realm(t),
                sip=p.sip.domain,
                started=p.began,
                now=now(),
                ai=bool(active_profile(db, t)),
                interpreter=profile_view(db, t) if admin else {},
                pstn=p.pstn,
                ip_forward=forwarding_enabled(),
                forwarding_pending=not admin and customer.legacy(a),
                forward_networks=os.getenv("RELAY_FORWARD_NETWORKS","") if admin else "",
                calls=calls,
                cdr=history,
                ledger=db.logs(t, "ledger") if can("billing") else [],
                audit=db.logs(t, "audit", 100) if can("audit") else [],
            )
        )

    async def revoke(self, t, i):
        self.pbx.sip.reg.pop((t, i), None)
        for sid, s in list(self.sessions.items()):
            if s["t"] == t and s["user"] == i:
                self.sessions.pop(sid, None)
        phone = self.pbx.phones.get((t, i))
        if phone:
            await phone.ws.close()

    def check_forward(self, db, t, a, i, x, admin):
        permit(scoped(a, "forward", i))
        if not admin:
            permit(db.get(t, "did", i) or db.get(t, "extension", i))
            permit(all(route_access(a, x.get(f, "")) for f in ("target", "fallback", "closed")))
        if not allows(a, "external"):
            permit("+" not in "".join(x.get(f, "") for f in ("target", "fallback", "closed", "alternates")))

    def save_forward(self, db, t, a, i, x, admin, edit):
        self.check_forward(db, t, a, i, x, admin)
        result = db.save(t, "forward", x, edit)
        # Remember who created the forwarding policy so later revocation applies to route selection.
        if not admin:
            db.put(t, "forward", {**db.get(t, "forward", i), "_owner": a["id"]})
        return result

    async def post(self, r):
        action = r.match_info["action"]
        x = await r.json() if r.content_type == "application/json" else {}
        require(isinstance(x, dict), "Expected JSON object")
        if action == "login":
            return await self.login(r, x)
        if action == "logout":
            self.sessions.pop(r.cookies["relay"], None)
            await self.close_revoked()
            res = json_response({"ok": True})
            res.del_cookie("relay")
            return res
        db, t, admin = self.db, r[TENANT], r[ADMIN]
        actor = r[SESSION]["user"]
        a = r[ACCOUNT]
        permit(self.sessions.get(r.cookies.get("relay", "")) is r[SESSION])
        if action == "customer":
            op = x["op"]
            if admin:
                if op == "list":
                    return json_response(dict(accounts=db.rows(t, "customer")))
                with db.conn:
                    if op == "assign":
                        customer.assigned(db, t, x)
                    elif op == "credit":
                        amount = money(x["amount"])
                        require(amount > 0, "Enter a positive amount")
                        customer.balance(db, t, x["user"], amount, x["note"])
                    else:
                        raise ValueError("Unknown admin action")
                    db.log(
                        t,
                        "audit",
                        dict(
                            event="Customer " + op,
                            actor=actor,
                            id=x["user"],
                            amount=x.get("amount"),
                        ),
                    )
                return json_response({"ok": True})
            if not db.get(t, "customer", actor):
                permit(customer.legacy(a) and (op=="view" or
                    (op=="edit" and x.get("kind")!="binding" and allows(a,"forward.write"))))
            if op == "view":
                return json_response(customer.view(self.pbx, t, actor))
            if op == "invoice":
                self.auth.check_rate(("invoice", t, actor), 10)
                return json_response(await customer.invoice(db, t, actor, x))
            permit(op == "edit")
            with db.conn:
                result = customer.edit(db, t, actor, x)
                db.log(
                    t,
                    "audit",
                    dict(event="Customer " + x["kind"], actor=actor, id=result["id"]),
                )
            return json_response(result)
        if action == "bulk_forward":
            ids = x.get("ids")
            require(isinstance(ids, list) and 1 <= len(ids) <= 500
                    and all(isinstance(v, str) for v in ids) and len(set(ids)) == len(ids),
                    "Choose 1–500 distinct configured numbers")
            with db.conn:
                for i in ids:
                    require(db.get(t, "did", i) or db.get(t, "extension", i), "Choose configured numbers")
                    old = db.get(t, "forward", i)
                    permit(allows(a, "forward.write" if old else "forward.create"))
                    data = {**(old or {}), "fallback": "", "closed": "", "when": "always", **{k: v for k, v in x.items() if k in (
                        "target", "enabled", "when", "closed", "fallback", "zone", "days",
                        "start", "start_min", "end", "end_min", "timeout")},
                        "id": i, "alternates": ""}
                    self.save_forward(db, t, a, i, data, admin, bool(old))
                db.log(t, "audit", dict(event="Bulk forwarding updated", actor=actor, count=len(ids)))
            return json_response({"count": len(ids)})
        if action == "bulk_did":
            permit(admin)
            ids = x.get("ids")
            require(isinstance(ids, list) and 1 <= len(ids) <= 500
                    and all(isinstance(v, str) for v in ids) and len(set(ids)) == len(ids),
                    "Enter 1–500 distinct DID numbers")
            with db.conn:
                for i in ids:
                    db.save(t, "did", dict(id=i, trunk=x["trunk"], target=x["target"]))
                db.log(t, "audit", dict(event="Bulk DID import", actor=actor, count=len(ids)))
            return json_response({"count": len(ids)})
        if action == "assign_routes":
            permit(admin)
            ids = x.get("users")
            groups, routes = x.get("route_groups", []), x.get("routes", [])
            require(isinstance(ids, list) and 1 <= len(ids) <= 500 and all(isinstance(v, str) for v in ids), "Choose users")
            for k, vals in (("froute", routes), ("fgroup", groups)):
                require(isinstance(vals, list) and all(isinstance(v, str) and db.get(t, k, v) for v in vals), "Choose existing routes/groups")
            with db.conn:
                for i in set(ids):
                    row = db.get(t, "member", i)
                    require(row, "Unknown user")
                    require(not db.get(t,"customer",i),"Use Customer accounts for portal assignments")
                    # Replace explicit assignments; never grant wildcard implicitly.
                    updated = dict(row, routes=sorted(set(routes)), route_groups=sorted(set(groups)), _revision=uid())
                    if row["owner"] != "admin":
                        parent = member(db, t, row["owner"])
                        require(parent and covers(parent, updated), "Assignments exceed delegated parent access")
                    db.put(t, "member", updated)
                db.log(t, "audit", dict(event="Bulk route assignments updated", actor=actor, count=len(set(ids))))
            for sid, session in list(self.sessions.items()):
                if session["t"] == t and (session["user"] in ids or not member(db, t, session["user"])):
                    self.sessions.pop(sid, None)
            await self.close_revoked()
            return json_response({"count": len(set(ids))})
        if action == "interpreter":
            permit(admin)
            with db.conn:
                configure_interpreter(db, t, x)
                db.log(t, "audit", dict(event="Interpreter provider configuration updated", actor=actor))
            return json_response({"ok": True})
        if action == "smtp":
            permit(admin)
            with db.conn:
                configure_smtp(db, x)
                db.log(
                    t,
                    "audit",
                    dict(event="Email settings updated", actor=actor, id="server"),
                )
            return json_response({"ok": True})
        if action == "password":
            permit(not admin)
            self.auth.check_rate(("password", t, actor), 6)
            old = x["current"]
            new = x["password"]
            require(
                isinstance(old, str)
                and 0 < len(old) <= 256
                and isinstance(new, str)
                and 12 <= len(new) <= 256
                and old != new,
                "Use a different password of 12–256 characters",
            )
            async with self.auth.pool:
                require(
                    await asyncio.to_thread(verify, old, a["_pw"]),
                    "Incorrect current password",
                )
                saved = await asyncio.to_thread(password, new)
            permit(
                self.sessions.get(r.cookies["relay"]) is r[SESSION]
                and a == member(db, t, actor)
            )
            with db.conn:
                db.put(t, "member", dict(a, _pw=saved, _revision=uid()))
                db.log(
                    t, "audit", dict(event="Password changed", actor=actor, id=actor)
                )
            for sid, ss in list(self.sessions.items()):
                if (ss["t"], ss["user"]) == (t, actor):
                    self.sessions.pop(sid, None)
            await self.close_revoked()
            res = json_response({"ok": True})
            res.del_cookie("relay")
            return res
        k, i = x.get("kind", ""), x.get("id", "")
        require(
            isinstance(k, str) and isinstance(i, str) and i == i.strip(),
            "Check identifier",
        )
        if action in ("save", "delete"):
            if k in ("froute", "fgroup", "ingress"):
                permit(admin)
            permit(
                k in KINDS
                and allows(
                    a,
                    k
                    + (
                        ".delete"
                        if action == "delete"
                        else ".write"
                        if x.get("edit")
                        else ".create"
                    ),
                )
            )
            old = db.get(t, k, i)
            permit(scoped(a, k, (old or x).get("campaign", "") if k == "lead" else i))
            if k == "lead":
                permit(scoped(a, k, x.get("campaign", (old or {}).get("campaign", ""))))
                require(
                    not reserved(self.pbx, t, i)
                    and (old or {}).get("status") != "Wrap-up"
                    and x.get("status") != "Wrap-up",
                    "Agent has this contact",
                )
            if k == "queue" and action == "save":
                permit(
                    all(
                        scoped(a, "extension", num.strip())
                        for num in x.get("members", "").split(",")
                    )
                )
            if k == "forward" and action == "save":
                self.check_forward(db, t, a, i, x, admin)
            if k == "did" and action == "save" and split_target(x.get("target", "")):
                permit(admin)
            if k == "extension" and action == "save" and x.get("outbound"):
                permit(allows(a, "external"))
            if k == "did" and action == "save" and x.get("target", "").startswith("+"):
                permit(allows(a, "external"))
            if action == "delete" and k in ("extension", "queue", "did", "campaign"):
                key = {
                    "extension": "numbers",
                    "did": "numbers",
                    "queue": "queues",
                    "campaign": "campaigns",
                }[k]
                require(
                    not any(
                        i in m[key] or (k == "extension" and m["line"] == i)
                        for m in db.rows(t, "member")
                    ),
                    "Remove explicit account assignments first",
                )
        elif action == "member":
            permit(allows(a, "users.write"))
        elif action == "tenant":
            permit(admin)
        elif action == "adjust":
            permit(allows(a, "billing.write"))
        elif action == "prompt":
            permit(allows(a, "ivr.write"))
        elif action == "import":
            permit(
                allows(a, "lead.create")
                and scoped(a, "campaign", x.get("campaign", ""))
            )
        elif action == "disposition":
            permit(
                allows(a, "lead.write")
                and scoped(
                    a, "campaign", (db.get(t, "lead", i) or {}).get("campaign", "")
                )
            )
            require(
                not reserved(self.pbx, t, i) and x.get("status") != "Wrap-up",
                "Contact in use",
            )
        elif action != "control":
            raise web.HTTPForbidden()
        result = {}
        revoke = False
        with db.conn:
            if action == "member":
                profile = db.get(t, "customer", x["id"].strip().lower())
                if profile:
                    permit(admin)
                    previous = db.get(t, "member", profile["id"])
                    for field in ("grants","line"):
                        x[field] = previous[field]
                    for field in ("numbers","routes","route_groups"):
                        x.setdefault(field,previous[field])
                if profile and not x.get("enabled", True):
                    for field in ("numbers","routes","route_groups"):
                        x[field]=previous[field]
                result = save_member(db, t, a, x)
                i = result["id"]
                if x.get("customer") or (profile and result["enabled"]):
                    permit(admin)
                    customer.assigned(db, t, dict(x, user=i))
            elif action == "save":
                if k == "extension" and x.get("edit") and not x.get("enabled", True):
                    require(
                        (t, i) not in self.pbx.lines,
                        "End the call before disabling the extension",
                    )
                result = (self.save_forward(db, t, a, i, x, admin, bool(x.get("edit")))
                          if k == "forward" else db.save(t, k, x, bool(x.get("edit"))))

                revoke = k == "extension" and (
                    bool(x.get("password")) or not result["enabled"]
                )
            elif action == "tenant":
                db.tenant(i, x["name"], money(x["credit"]))
            elif action == "delete":
                require(k in KINDS and db.get(t, k, i), "Unknown record")
                require(
                    k != "extension" or (t, i) not in self.pbx.lines,
                    "Hang up before deleting",
                )
                revoke = k == "extension"
                if k in ("froute", "fgroup"):
                    prefix, scope = ("route:", "routes") if k == "froute" else ("group:", "route_groups")
                    target = prefix + i
                    require(not any(i in m.get(scope, []) for m in db.rows(t, "member")), "Remove explicit route assignments first")
                    for related in ("forward", "did", "ingress"):
                        for row in db.rows(t, related):
                            require(target not in (row.get("target"), row.get("fallback"), row.get("closed")),
                                    f"In use by {related} {row['id']}")
                    if k == "froute":
                        require(not any(i in g["members"].split(",") for g in db.rows(t, "fgroup")), "Remove route from groups first")
                references = {
                    "campaign": ("lead",),
                    "trunk": ("rate", "did"),
                    "extension": ("queue",),
                }
                for related in references.get(k, ()):
                    for row in db.rows(t, related):
                        require(
                            i
                            not in [
                                row.get("trunk"),
                                row.get("campaign"),
                                *row.get("members", "").split(","),
                            ],
                            f"In use by {related} {row['id']}",
                        )
                db.sql(
                    "DELETE FROM config WHERE tenant=? AND kind=? AND id=?", (t, k, i)
                )
            elif action == "adjust":
                db.adjust(t, money(x["amount"]), x["note"].strip())
            elif action == "disposition":
                a = db.get(t, "lead", i)
                require(a, "Unknown lead")
                db.save(
                    t,
                    "lead",
                    {
                        **a,
                        "status": x["status"],
                        "notes": x.get("notes", ""),
                        "due": x.get("due", ""),
                        "owner": "",
                    },
                    True,
                )
            elif action == "import":
                items = x["rows"]
                require(
                    isinstance(items, list) and 0 < len(items) <= 1000,
                    "Use 1–1000 rows",
                )
                for item in items:
                    db.save(
                        t,
                        "lead",
                        dict(
                            name=item["name"],
                            number=item["number"],
                            campaign=x["campaign"],
                            consent=item["consent"] is True,
                        ),
                    )
            elif action == "control":
                call = self.pbx.calls.get(i)
                require(call and call.t == t, "Call ended")
                require(
                    allows(a, "control")
                    or any(
                        isinstance(leg, WebLeg) and leg.phone.sid == r.cookies["relay"]
                        for leg in (call.a, call.b)
                    ),
                    "Not a participant",
                )
                if x["control"] == "translate":
                    permit(allows(a, "interpret"))
                call.action(x["control"], x)
            elif action != "prompt":
                raise web.HTTPNotFound()
            if action != "prompt":
                db.log(
                    t,
                    "audit",
                    dict(
                        event=action + " " + (x.get("control", "") or k),
                        id=i,
                        actor=actor,
                    ),
                )
        if action == "prompt":
            i = r.query["id"]
            raw = await r.read()
            permit(self.sessions.get(r.cookies["relay"]) is r[SESSION])
            pcm = prompt(io.BytesIO(raw))
            a = db.get(t, "ivr", i)
            require(a, "Unknown menu")
            with db.conn:
                (db.dir / f"{t}-{i}.pcm").write_bytes(pcm)
                db.put(t, "ivr", dict(a, prompt=True))
                db.log(t, "audit", dict(event="Upload prompt", id=i, actor=actor))
        if action == "member":
            for sid, sess in list(self.sessions.items()):
                if sess["t"] == t and (
                    sess["user"] == i or not member(db, t, sess["user"])
                ):
                    self.sessions.pop(sid, None)
            await self.close_revoked()
        if revoke:
            await self.revoke(t, i)
        return json_response(result)

    async def close_revoked(self):
        for f in list(self.pbx.phones.values()):
            if f.sid not in self.sessions:
                await f.ws.close()

    async def ws(self, r):
        p, t = self.pbx, r[TENANT]
        account = r[ACCOUNT]
        permit(allows(account, "phone"))
        ext = r.query.get("ext", account["line"])
        permit(r[ADMIN] or ext == account["line"])
        key = t, ext
        a = self.db.get(t, "extension", ext)
        require(a and a["enabled"], "Enable this extension first")
        require(key not in p.phones and key not in p.lines, "Line in use")
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=131072)
        await ws.prepare(r)
        if (
            key in p.phones
            or key in p.lines
            or r.cookies["relay"] not in self.sessions
            or self.db.get(t, "extension", ext) != a
        ):
            await ws.close()
            return ws
        phone = Phone(ws, t, ext)
        p.phones[key] = phone
        sid = r.cookies["relay"]

        phone.sid = sid
        desk = Desk(p, phone, account)

        async def expire():
            while sid in self.sessions and r[SESSION]["expires"] > now():
                desk.tick()
                await asyncio.sleep(1)
            await ws.close()

        task = asyncio.create_task(expire())
        try:
            async for msg in ws:
                if (
                    sid not in self.sessions
                    or r[SESSION]["expires"] <= now()
                    or msg.type != WSMsgType.TEXT
                ):
                    break
                try:
                    x = msg.json()
                    action = x["type"]
                    leg = phone.leg
                    if action == "offer":
                        require(not phone.ready, "Already connected")
                        await phone.offer(x["sdp"])
                    elif action in (
                        "pause",
                        "ready",
                        "sync",
                        "join",
                        "next",
                        "call",
                        "skip",
                        "dispose",
                    ):
                        desk.command(x)
                    elif leg:
                        if (
                            action == "accept"
                            and not leg.accepted
                            and leg is not leg.call.a
                        ):
                            leg.answer()
                        if action == "end":
                            leg.remote_end("Ended" if leg.accepted else "Rejected")
                        if action == "mute":
                            leg.mute = not leg.mute
                            leg.audio.clear()
                            phone.notify("muted", muted=leg.mute)
                        if action == "digit" and re.fullmatch(r"[0-9#*]", x["digit"]):
                            leg.call.dtmf(leg, x["digit"])
                except (ValueError, KeyError, TypeError, AttributeError) as e:
                    phone.notify("error", message=str(e))
        finally:
            task.cancel()
            if phone.leg:
                phone.leg.remote_end("Disconnected")
            p.phones.pop(key, None)
            await phone.pc.close()
        return ws


def main():
    os.umask(0o077)
    path = Path(os.getenv("RELAY_DATA", str(BASE / "data")))
    pw = os.getenv("RELAY_ADMIN_PASSWORD") or secrets.token_urlsafe(18)
    db = Store(path, pw)
    if db.first:
        print(
            "Initial admin password (shown once):",
            pw if not os.getenv("RELAY_ADMIN_PASSWORD") else "from environment",
            flush=True,
        )
    ip = os.getenv("RELAY_IP", "127.0.0.1")
    p = Switch(
        db,
        os.getenv("RELAY_BIND", ip),
        ip,
        int(os.getenv("RELAY_SIP_PORT", "5060")),
        int(os.getenv("RELAY_RTP", "24000")),
    )
    web.run_app(
        Server(p).app,
        host=os.getenv("RELAY_HTTP_BIND", "127.0.0.1"),
        port=int(os.getenv("RELAY_HTTP_PORT", "8080")),
        access_log=None,
    )


if __name__ == "__main__":
    main()
