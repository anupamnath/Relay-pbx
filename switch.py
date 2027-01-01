import customer
"""One cooperative call controller per session, plus a single 50 Hz media clock."""

import asyncio, logging, math, os, time
from collections import defaultdict, deque
from store import window, uid, now, money, require, LANGS
from media import BEEP, RING, SILENCE, WebLeg, cost, mix, writer, Interpreter
from sip import SIP, SipLeg
from routing import split_target, permitted_ip, enabled as forwarding_enabled
from access import member, route_access, scoped, allows
from providers import active_profile


def active(rule):
    if rule["when"] != "schedule":
        return rule["when"] == "always"
    return window(rule)


class Switch:
    def __init__(self, db, bind="127.0.0.1", ip="127.0.0.1", port=5060, rtp=24000):
        self.db = db
        self.phones = {}
        self.calls = {}
        self.cursor = defaultdict(int)
        self.lines = {}
        self.waiting = defaultdict(deque)
        self.rooms = defaultdict(set)
        self.route_calls = defaultdict(set)
        self.route_health = {}
        self.idle_since = {}

        self.sip = SIP(self, bind, ip, port, rtp)
        self.limit = int(os.getenv("RELAY_MAX_CALLS", "32"))
        self.paid_cap = int(os.getenv("RELAY_PAID_LIMIT", "3600"))
        require(60 <= self.paid_cap <= 3600, "Paid cap must be 60–3600 seconds")
        self.pstn = os.getenv("RELAY_PSTN") == "1"
        self.ai = bool(os.getenv("RELAY_TRANSLATE_KEY"))
        self.began = now()

    async def listen(self):
        await self.sip.listen()
        self.worker = asyncio.create_task(self.media_clock())
        self.health_worker = asyncio.create_task(self.check_routes())

    async def check_routes(self):
        while True:
            current = {}
            if forwarding_enabled():
                for tenant in self.db.tenants():
                    t = tenant["id"]
                    for r in self.db.rows(t, "froute"):
                        if r["enabled"] and r["probe"] and permitted_ip(r["host"]):
                            current[t, r["id"]] = await self.sip.probe((r["host"], r["port"]))
            self.route_health = current
            await asyncio.sleep(20)

    def route_status(self, t, r):
        return self.route_health.get((t, r), "Unknown")

    def mark_idle(self, t, n):
        key = t, n
        if self.status(t, n) == "Available":
            self.idle_since.setdefault(key, time.monotonic())
        else:
            self.idle_since.pop(key, None)
        return self.idle_since.get(key, float("inf"))

    def take_slot(self, key, call, limit):
        used = self.route_calls[key]
        if len(used) >= limit and call.id not in used:
            return False
        used.add(call.id)
        return True

    def free_slot(self, key, call):
        self.route_calls[key].discard(call.id)
        if not self.route_calls[key]:
            self.route_calls.pop(key, None)


    async def stop(self):
        for call in list(self.calls.values()):
            call.end("Stopped")
        for phone in list(self.phones.values()):
            await phone.ws.close()
        await asyncio.gather(
            *(c.worker for c in list(self.calls.values())), return_exceptions=True
        )
        self.worker.cancel()
        self.health_worker.cancel()
        await asyncio.gather(self.worker, self.health_worker, return_exceptions=True)
        self.sip.sock.close()
        self.db.conn.close()

    def start(self, t, a, dest, direction="internal", lead="", ingress=None):
        c = Call(self, t, a, dest, direction, lead, ingress)
        self.calls[c.id] = c
        if len(self.calls) > self.limit:
            c.end("Capacity")
        elif direction != "inbound":
            if (t, a.who) in self.lines:
                c.end("Busy")
            else:
                self.lines[t, a.who] = c
                self.mark_idle(t, a.who)
        c.worker = asyncio.create_task(c.run())
        return c

    def status(self, t, n):
        x = self.db.get(t, "extension", n)
        if not x or not x["enabled"]:
            return "Disabled"
        if (t, n) in self.lines:
            return "On call"
        if x["dnd"]:
            return "Do not disturb"
        phone = self.phones.get((t, n))
        if phone and not phone.ready:
            return "Offline"
        if phone and phone.paused:
            return "Paused"
        if phone or self.sip.get(t, n):
            return "Available"
        return "Offline"

    def target(self, c, n):
        state = self.status(c.t, n)
        if state != "Available":
            return None
        phone = self.phones.get((c.t, n))
        if phone:
            if phone.leg:
                return None
            leg = WebLeg(phone)
        else:
            addr, uri, _ = self.sip.get(c.t, n)
            leg = SipLeg(self.sip, n, addr, uri)
        self.lines[c.t, n] = c
        self.mark_idle(c.t, n)
        return leg

    async def media_clock(self):
        tick = 0
        deadline = time.monotonic()
        while True:
            if tick % 250 == 0:
                self.sip.clean()
                for workspace in self.db.tenants():
                    t = workspace["id"]
                    for ext in self.db.rows(t, "extension"):
                        self.mark_idle(t, ext["id"])

            for c in tuple(self.calls.values()):
                try:
                    c.frame(tick)
                except Exception:
                    logging.exception("Media fault")
                    c.end("Media error")
            for members in list(self.rooms.values()):
                frames = {c: c.a.take() for c in members if not c.hold}
                for c in frames:
                    c.a.send(mix(*(pcm for p, pcm in frames.items() if p != c)))
            tick += 1
            deadline += 0.02
            if time.monotonic() - deadline > 0.05:
                deadline = time.monotonic()
            await asyncio.sleep(max(0, deadline - time.monotonic()))


class Call:
    def __init__(self, pbx, t, a, dest, direction, lead, ingress=None):
        self.pbx, self.db, self.t = pbx, pbx.db, t
        self.a, self.b = a, None
        a.call = self
        self.id = uid()
        self.dest = self.target = dest
        self.direction, self.lead = direction, lead
        self.begin, self.began = now(), time.monotonic()
        self.connected = self.first = self.paid = self.finish = 0
        self.state = "Routing"
        self.why = ""
        self.notice = ""
        self.hold = False
        self.stopped = asyncio.Event()
        self.digits = asyncio.Queue(32)
        self.prompt = b""
        self.candidates = []
        self.rate = self.ai = self.rec = self.vm = None
        self.mailbox = self.recording = self.room = self.next = ""
        self.visited = set()
        self.duration = 3600
        self.allow_external = False
        self.want_record = False
        self.beep = 0
        self.ingress = ingress
        self.forward_route = self.forward_group = ""
        self.route_attempts = []
        self.route_owner = ""
        self.customer = self.flow = self.vendor = ""
        self.attempts = []
        self.destination_profile = {}
        self.payout = 0
        self.held = 0

    def info(self):
        return dict(
            id=self.id,
            src=self.a.who,customer=self.customer,flow=self.flow,vendor=self.vendor,attempts=self.attempts,
            payout=self.payout if self.first else 0,
            dest=self.dest,
            target=self.b.who if self.b else self.target,
            direction=self.direction,
            state="On hold" if self.hold else self.state,
            start=self.begin,
            seconds=int(time.monotonic() - self.first) if self.first else 0,
            notice=self.notice,
            interpreting=self.ai.lang if self.ai else [],
            ready=bool(self.ai and all(self.ai.ready)),
            captions=self.ai.text if self.ai else [],
            recording=bool(self.rec),
            lead=self.lead,
            forward_route=self.forward_route,
            forward_group=self.forward_group,
            ingress=self.ingress["id"] if self.ingress else "",
            route_attempts=list(self.route_attempts),

        )

    def end(self, reason="Ended"):
        if not self.stopped.is_set():
            self.why = reason
            self.finish = time.monotonic()
            self.stopped.set()

    def left(self, leg):
        if leg is self.a or leg is self.b:
            self.end(leg.reason if leg is self.a or not self.connected else "Ended")

    def answer(self):
        if not self.a.accepted:
            self.a.answer()
        self.first = self.first or time.monotonic()

    def dtmf(self, leg, d):
        if leg is self.a and self.state == "Menu" and not self.digits.full():
            self.digits.put_nowait(d)
        elif self.state == "Voicemail" and d == "#":
            self.end("Message")
        elif self.b:
            other = self.b if leg is self.a else self.a
            if isinstance(other, SipLeg):
                other.digit(d)
            else:
                other.phone.notify("digit", number=d)

    def disable_ai(self, msg=""):
        self.notice = msg
        if self.ai:
            self.ai.close()
        self.ai = None

    def action(self, action, data):
        if action == "end":
            self.end()
            return
        require(
            self.b and self.connected and not self.stopped.is_set(),
            "Requires a connected two-party call",
        )
        if action == "hold":
            self.hold = not self.hold
            if self.hold and self.ai:
                self.disable_ai("Interpreter stopped for hold")
            self.a.audio.clear()
            self.b.audio.clear()
        elif action == "transfer":
            target = data["target"]
            require(
                not self.rate and not self.forward_route and self.pbx.status(self.t, target) == "Available",
                "Choose an available internal extension on a free call",
            )
            self.disable_ai()
            self.next = target
        elif action == "translate":
            if self.ai:
                self.disable_ai()
                return
            require(
                active_profile(self.db, self.t) and data.get("consent") is True and not self.hold,
                "Configure the provider and confirm consent",
            )
            langs = [data["from"], data["to"]]
            require(
                all(x in LANGS for x in langs) and langs[0] != langs[1],
                "Choose two different languages",
            )
            self.notice = ""
            self.ai = Interpreter(self, langs, active_profile(self.db, self.t))
        else:
            raise ValueError("Unknown control")

    def frame(self, tick):
        if self.stopped.is_set():
            return
        tm = time.monotonic()
        if self.connected and self.destination_profile and tm-self.connected>=self.destination_profile["maximum"]:
            self.end("Duration limit")
        if tm - self.began >= 14400 or (self.paid and tm - self.paid >= self.duration):
            self.end("Time limit")
            return
        if self.state == "Conference" or not self.a.accepted:
            return
        if self.prompt:
            self.a.send(self.prompt[:320].ljust(320, b"\0"))
            self.prompt = self.prompt[320:]
            self.a.audio.clear()
        elif self.beep:
            self.a.send(BEEP)
            self.beep -= 1
            self.a.audio.clear()
        elif self.vm:
            self.vm.writeframesraw(self.a.take())
            self.a.send(SILENCE)
        elif not self.b or not self.connected:
            self.a.send(
                RING
                if self.state in ("Ringing", "Waiting") and tick % 200 < 45
                else SILENCE
            )
            self.a.audio.clear()
        elif self.hold or self.a.hold or self.b.hold:
            if self.ai:
                self.disable_ai("Interpreter stopped for hold")
            self.a.audio.clear()
            self.b.audio.clear()
            self.a.send(SILENCE)
            self.b.send(SILENCE)
        else:
            left, right = self.a.take(), self.b.take()
            if self.rec:
                self.rec.writeframesraw(mix(left, right))
            if self.ai:
                left = self.ai.feed(0, left)
                right = self.ai.feed(1, right)
            self.a.send(right)
            self.b.send(left)

    async def pause(self, seconds):
        try:
            await asyncio.wait_for(self.stopped.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    def release(self, leg, reason):
        leg.close(reason)
        if not getattr(leg, "route_id", "") and self.pbx.lines.get((self.t, leg.who)) is self:
            self.pbx.lines.pop((self.t, leg.who), None)
            self.pbx.mark_idle(self.t, leg.who)


    async def ring(self, legs, timeout, caller):
        self.candidates = legs
        self.state = "Ringing"
        if isinstance(self.a, SipLeg) and not self.a.accepted:
            self.a.req.reply(180, self.a.tag)
        for b in legs:
            b.call = self
            if isinstance(b, SipLeg):
                if isinstance(self.a, SipLeg):
                    b.hops = self.a.hops
                await b.open()
            if not self.stopped.is_set():
                b.ring(caller)
        deadline = time.monotonic() + timeout
        why = "No answer"
        while time.monotonic() < deadline and not self.stopped.is_set():
            self.b = next((b for b in legs if b.accepted and not b.closed), None)
            if self.b:
                break
            if all(b.closed for b in legs):
                why = legs[0].reason
                break
            await self.pause(0.04)
        for b in legs:
            if b != self.b:
                self.release(b, why)
        self.candidates = []
        if not self.b:
            return why
        self.answer()
        self.state = "Connected"
        self.connected = time.monotonic()
        if self.customer:
            with self.db.conn:self.db.put(self.t,"repeat",self.repeat)
        if self.rate:
            self.paid = self.connected
        agent = None if self.forward_route else self.db.get(self.t, "extension", self.b.who)
        if (self.want_record or (agent and agent["record"])) and not self.rec:
            self.recording = self.id + "-call.wav"
            self.rec = writer(self.db.dir / self.recording)
        self.a.audio.clear()
        self.b.audio.clear()
        while not self.stopped.is_set():
            if self.next:
                self.release(self.b, "Transferred")
                self.b = None
                self.connected = 0
                self.hold = False
                return "Transfer"
            await self.pause(0.05)
        return "Ended"

    async def outbound(self, n, timeout=40):
        if not (self.pbx.pstn and self.allow_external) or self.db.get(self.t, "dnc", n):
            return "Forbidden"
        rates = sorted(
            [
                r
                for r in self.db.rows(self.t, "rate")
                if r["enabled"] and n.startswith(r["id"])
            ],
            key=lambda r: -len(r["id"]),
        )
        if not rates:
            return "Not found"
        rate = rates[0]
        tr = self.db.get(self.t, "trunk", rate["trunk"])
        if not tr or not tr["enabled"] or not tr["outbound"]:
            return "Forbidden"
        price = money(rate["price"])
        account = next(d for d in self.db.tenants() if d["id"] == self.t)
        available = account["balance"] + account["credit"] - account["held"]
        block = rate["block"]
        available_seconds = (available * 60 // price // block) * block
        self.duration = min(self.pbx.paid_cap, available_seconds)
        if self.duration < block:
            return "Insufficient credit"
        self.db.reserve(self.t, self.id, cost(self.duration, price, block))
        self.rate = rate
        self.direction = "outbound" if self.direction != "inbound" else "forwarded"
        uri = f"sip:{n}@{tr['host']}:{tr['port']}"
        b = SipLeg(self.pbx.sip, n, (tr["host"], tr["port"]), uri, carrier=True)
        return await self.ring([b], timeout, tr["caller"])

    def release_reservation(self):
        if self.rate and not self.paid:
            with self.db.conn:
                self.db.sql("DELETE FROM reserved WHERE id=? AND tenant=?", (self.id, self.t))
            self.held=0
            self.rate = None
            self.duration = 3600

    def route_policy(self, target):
        if not self.route_owner:
            return True
        a = member(self.db, self.t, self.route_owner)
        return bool(a and allows(a, "forward") and scoped(a, "forward", self.route_source)
                    and route_access(a, target))

    async def ip_route(self, target):
        ref = split_target(target)
        if not ref or not forwarding_enabled() or not self.route_policy(target):
            return "Forbidden"
        kind, ident = ref
        obj = self.db.get(self.t, kind, ident)
        if not obj or not obj["enabled"]:
            return "Not found"
        group_key = None
        if kind == "fgroup":
            group_key = (self.t, "group", ident)
            if not self.pbx.take_slot(group_key, self, obj["limit"]):
                return "Capacity"
            self.forward_group = ident
            routes = obj["members"].split(",")
            if obj["strategy"] == "round-robin":
                pos = self.pbx.cursor[group_key] % len(routes)
                self.pbx.cursor[group_key] += 1
                routes = routes[pos:] + routes[:pos]
        else:
            routes = [ident]
        last = "Unregistered"
        try:
            for rid in routes:
                if self.stopped.is_set() or not self.route_policy(target):
                    break
                route = self.db.get(self.t, "froute", rid)
                if not route or not route["enabled"] or not permitted_ip(route["host"]):
                    continue
                addr = route["host"], route["port"]
                if (addr == (self.pbx.sip.ip, self.pbx.sip.port)
                    or addr == (self.pbx.sip.bind, self.pbx.sip.port)
                    or addr == getattr(self.a, "addr", None)):
                    last = "Routing loop"
                    continue
                if route["probe"] and self.pbx.route_status(self.t, rid) == "Down":
                    continue
                key = (self.t, "route", rid)
                if not self.pbx.take_slot(key, self, route["limit"]):
                    last = "Capacity"
                    continue
                try:
                    price = money(route["price"])
                    target_user = self.destination_profile.get("destination") or route["user"] or self.dest
                    if self.customer and (
                        not customer.member(self.db, self.t, self.customer)
                        or self.dest
                        not in self.db.get(self.t, "customer", self.customer)["numbers"]
                        or target
                        not in [
                            v["id"]
                            for v in customer.eligible(self.db, self.t, self.customer)
                        ]
                    ):
                        return "Forbidden"
                    if self.customer and route["user"] and route["user"] != target_user:
                        continue
                    if self.db.get(self.t, "dnc", target_user) or self.db.get(
                        self.t, "dnc", self.dest
                    ):
                        last = "Forbidden"
                        continue
                    if price:
                        if not self.pbx.pstn or not self.allow_external:
                            last = "Forbidden"
                            continue
                        account = next(
                            w for w in self.db.tenants() if w["id"] == self.t
                        )
                        available = (
                            account["balance"] + account["credit"] - account["held"]
                        )
                        if self.customer:
                            available = self.db.get(self.t, "customer", self.customer)[
                                "balance"
                            ] - sum(
                                c.held
                                for c in self.pbx.calls.values()
                                if c.t == self.t and c.customer == self.customer
                            )
                        block = route["block"]
                        affordable = (available * 60 // price // block) * block
                        self.duration = min(self.pbx.paid_cap, affordable)
                        if self.duration < block:
                            last = "Insufficient credit"
                            continue
                        if self.customer:
                            self.held = cost(self.duration, price, block)
                        else:
                            self.db.reserve(
                                self.t, self.id, cost(self.duration, price, block)
                            )
                        self.rate = route
                    self.forward_route = rid
                    self.route_attempts.append(rid)
                    if self.direction == "inbound":
                        self.direction = "forwarded"
                    leg = SipLeg(
                        self.pbx.sip,
                        target_user,
                        addr,
                        f"sip:{target_user}@{addr[0]}:{addr[1]}",
                        carrier=True,
                    )
                    leg.route_id = rid
                    last = await self.ring(
                        [leg],
                        self.destination_profile.get("ring", route["timeout"]),
                        route["caller"] or self.a.who,
                    )
                    if (
                        self.stopped.is_set()
                        or self.connected
                        or self.paid
                        or last in ("Ended", "Transfer")
                    ):
                        return last
                finally:
                    self.release_reservation()
                    self.pbx.free_slot(key, self)
            return last
        finally:
            if group_key:
                self.pbx.free_slot(group_key, self)

    async def queue(self, obj):
        key = self.t, obj["id"]
        q = self.pbx.waiting[key]
        q.append(self.id)
        self.answer()
        members = obj["members"].split(",")
        end = time.monotonic() + obj["timeout"]
        try:
            while time.monotonic() < end and not self.stopped.is_set():
                self.state = "Waiting"
                if q[0] == self.id:
                    j = (
                        self.pbx.cursor[key] % len(members)
                        if obj["mode"] == "round-robin"
                        else 0
                    )
                    legs = []
                    order = members[j:] + members[:j]
                    if obj["mode"] == "longest-idle":
                        order = sorted(members, key=lambda n: self.pbx.mark_idle(self.t, n))
                    for n in order:
                        phone = self.pbx.phones.get((self.t, n))
                        if (
                            phone
                            and hasattr(phone, "desk")
                            and obj["id"] not in phone.desk.groups
                        ):
                            continue
                        leg = self.pbx.target(self, n)
                        if leg:
                            legs.append(leg)
                            if obj["mode"] != "simultaneous":
                                self.pbx.cursor[key] = members.index(n) + 1
                                break
                    if legs:
                        q.popleft()
                        result = await self.ring(
                            legs, min(12, end - time.monotonic()), self.a.who
                        )
                        if result in ("Transfer", "Ended"):
                            return result
                        q.appendleft(self.id)
                await self.pause(0.3)
            return "No answer"
        finally:
            if self.id in q:
                q.remove(self.id)

    async def menu(self, obj):
        self.state = "Menu"
        self.answer()
        path = self.db.dir / f"{self.t}-{obj['id']}.pcm"
        if obj["prompt"] and path.exists():
            self.prompt = path.read_bytes()
        else:
            self.beep = 10
        options = dict(s.split("=") for s in obj["options"].split(","))
        end = time.monotonic() + len(self.prompt) / 16000 + 10
        while time.monotonic() < end and not self.stopped.is_set():
            if not self.digits.empty():
                digit = self.digits.get_nowait()
                if digit in options:
                    self.prompt = b""
                    self.beep = 0
                    return options[digit]
            await self.pause(0.05)
        return obj["fallback"]

    async def voicemail(self, n):
        self.state = "Voicemail"
        self.answer()
        self.mailbox = n
        self.beep = 18
        self.vm = writer(self.db.dir / (self.id + "-mail.wav"))
        await self.pause(120)
        return "Message"

    async def follow(self, rule):
        """Run a personal ring list, then return a fallback or the ring outcome."""
        choices = [rule["target"]] + [
            v for v in rule.get("alternates", "").split(",") if v
        ]
        fallback = rule.get("fallback", "")
        if len(choices) == 1 and not fallback:
            self.single_timeout = rule.get("timeout")
            return choices[0], ""
        if len(choices) == 1 and not self.db.get(self.t, "extension", choices[0]):
            if split_target(choices[0]):
                why = await self.ip_route(choices[0])
                if self.stopped.is_set() or self.connected or self.paid:
                    return "", why
                return fallback, why
            if choices[0].startswith("+"):
                why = await self.outbound(choices[0], rule.get("timeout", 40))
                if self.stopped.is_set() or self.paid:
                    return "", why
                if self.rate:
                    with self.db.conn:
                        self.db.sql(
                            "DELETE FROM reserved WHERE id=? AND tenant=?",
                            (self.id, self.t),
                        )
                    self.rate = None
                    self.duration = 0
                return fallback, why
            return choices[0], ""
        mode = rule.get("strategy", "ordered")
        if mode == "round-robin":
            key = (self.t, "fwd:" + rule["id"])
            j = self.pbx.cursor[key] % len(choices)
            self.pbx.cursor[key] += 1
            choices = choices[j:] + choices[:j]
        groups = [choices] if mode == "simultaneous" else [[n] for n in choices]
        reason = "Unregistered"
        for group in groups:
            if self.stopped.is_set():
                break
            legs = [
                leg
                for n in group
                if n not in self.visited and (leg := self.pbx.target(self, n))
            ]
            if legs:
                self.target = legs[0].who
                reason = await self.ring(legs, rule.get("timeout", 20), self.a.who)
                if reason == "Transfer":
                    target, self.next = self.next, ""
                    return target, reason
                if self.stopped.is_set() or self.connected:
                    return "", reason
        return fallback, reason

    async def route(self, n):
        last = "Not found"
        while not self.stopped.is_set():
            ring_timeout, self.single_timeout = (
                getattr(self, "single_timeout", None),
                None,
            )
            self.target = n
            if n in self.visited or len(self.visited) >= 12:
                return "Routing loop"
            self.visited.add(n)

            def get(k):
                item = self.db.get(self.t, k, n)
                return item if item and item["enabled"] else None

            inbound = self.direction == "inbound" and len(self.visited) == 1
            did = get("did") if inbound else None
            if inbound and not did:
                if self.ingress:
                    return await self.ip_route(self.ingress["target"])
                return "Not found"
            if did:
                for account in self.db.rows(self.t,"customer"):
                    if n in account["numbers"]:
                        return await customer.dispatch(self,account["id"])
            rule = get("forward")
            if rule and active(rule):
                self.route_owner, self.route_source = rule.get("_owner", ""), rule["id"]
                n, last = await self.follow(rule)
                if not n:
                    return last
                continue
            if rule and rule["when"] == "schedule" and rule.get("closed"):
                self.route_owner, self.route_source = rule.get("_owner", ""), rule["id"]
                n = rule["closed"]
                continue
            if did:
                self.route_owner, self.route_source = did.get("_owner", ""), did["id"]
                n = did["target"]
                continue
            if split_target(n):
                return await self.ip_route(n)
            if n.startswith("+"):
                return await self.outbound(n, ring_timeout or 40)
            if obj := get("extension"):
                leg = self.pbx.target(self, n)
                if leg:
                    last = await self.ring(
                        [leg], ring_timeout or obj["timeout"], self.a.who
                    )
                else:
                    last = (
                        "Unregistered"
                        if self.pbx.status(self.t, n) == "Offline"
                        else "Busy"
                    )
                if self.stopped.is_set():
                    return last
                condition = {
                    "Unregistered": "offline",
                    "Busy": "busy",
                    "Rejected": "busy",
                    "No answer": "noanswer",
                }.get(last)
                if rule and rule["when"] == condition:
                    self.route_owner, self.route_source = rule.get("_owner", ""), rule["id"]
                    n, last = await self.follow(rule)
                    if not n:
                        return last
                    continue
                if last != "Transfer":
                    if obj["mailbox"]:
                        return await self.voicemail(n)
                    return last
            elif obj := get("queue"):
                last = await self.queue(obj)
                if last != "Transfer":
                    if obj["fallback"]:
                        n = obj["fallback"]
                        continue
                    return last
            elif obj := get("ivr"):
                n = await self.menu(obj)
                if not n:
                    return "No answer"
                continue
            elif get("room"):
                members = self.pbx.rooms[self.t, n]
                if len(members) >= 8:
                    return "Capacity"
                self.room = n
                self.state = "Conference"
                self.answer()
                members.add(self)
                await self.stopped.wait()
                return "Ended"
            else:
                return "Not found"
            if last == "Transfer":
                n, self.next = self.next, ""
        return last

    async def run(self):
        try:
            if isinstance(self.a, SipLeg) and not self.stopped.is_set():
                await self.a.open()
            if self.direction != "inbound":
                user = self.db.get(self.t, "extension", self.a.who)
                if not user or not user["enabled"]:
                    self.end("Forbidden")
                else:
                    self.allow_external = user["outbound"] and (
                        not isinstance(self.a, WebLeg) or self.a.phone.external
                    )
                    self.want_record = user["record"]
            else:
                self.allow_external = os.getenv("RELAY_PAID_FORWARD") == "1"
            if not self.stopped.is_set():
                if self.ingress:
                    ingress_key = (self.t, "ingress", self.ingress["id"])
                    if not self.pbx.take_slot(ingress_key, self, self.ingress["limit"]):
                        self.end("Capacity")
                    else:
                        try:
                            self.end(await self.route(self.dest))
                        finally:
                            self.pbx.free_slot(ingress_key, self)
                else:
                    self.end(await self.route(self.dest))

        except asyncio.CancelledError:
            self.end("Stopped")
        except Exception:
            logging.exception("Call failed")
            self.end("Failed")
        finally:
            self.disable_ai()
            if self.room:
                self.pbx.rooms[self.t, self.room].discard(self)
            for leg in [self.a, self.b, *self.candidates]:
                if leg:
                    self.release(leg, self.why)
            if self.rec:
                self.rec.close()
            if self.vm:
                self.vm.close()
            self.pbx.calls.pop(self.id, None)
            bill = (
                min(self.duration, max(1, math.ceil(self.finish - self.paid)))
                if self.paid
                else 0
            )
            charge = (
                cost(bill, money(self.rate["price"]), self.rate["block"]) if bill else 0
            )
            result = (
                "Voicemail" if self.mailbox else "Answered" if self.first else self.why
            )
            r = {
                **self.info(),
                "seconds": max(0, math.ceil(self.finish - self.first))
                if self.first
                else 0,
                "billsec": bill,
                "amount": charge,
                "state": result,
                "reason": self.why,
                "mailbox": self.mailbox,
                "recording": self.recording,
                "captions": [],
            }
            if self.customer:
                with self.db.conn:
                    if charge:
                        customer.balance(self.db,self.t,self.customer,-charge,"Call "+self.id)
                    self.db.log(self.t,"cdr",r)
            else:
                self.db.settle(self.t, self.id, charge, r)
