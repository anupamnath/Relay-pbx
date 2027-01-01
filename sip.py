"""IPv4 SIP/UDP user agent, registrar and RTP termination for a trusted network."""

import asyncio, audioop, hashlib, hmac, ipaddress, os, re, secrets, struct, time
from email.message import Message
from urllib.request import parse_http_list, parse_keqv_list
from store import DIAL, digest, uid, require
from media import Leg, lib
from routing import available_ingress, permitted_ip

REASONS = {
    100: "Trying",
    180: "Ringing",
    200: "OK",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    408: "Request Timeout",
    480: "Temporarily Unavailable",
    481: "Call/Transaction Does Not Exist",
    483: "Too Many Hops",
    486: "Busy Here",
    487: "Request Terminated",
    488: "Not Acceptable Here",
    500: "Server Error",
    501: "Not Implemented",
    503: "Service Unavailable",
    603: "Decline",
}
STATUS = {
    "Busy": 486,
    "Rejected": 603,
    "Cancelled": 487,
    "Unregistered": 480,
    "Not found": 404,
    "Forbidden": 403,
    "No answer": 480,
    "Capacity": 503,
}


def token(n=8):
    return secrets.token_hex(n)


def tag(s):
    m = re.search(r";tag=([^;\s>]+)", s, re.I)
    return m[1] if m else ""


def number(uri):
    m = re.search(r"sip:([+0-9]+)@", uri, re.I)
    return m[1] if m else ""


def uri_of(contact):
    m = re.search(r"sip:[^>\s,]+", contact, re.I)
    return m[0] if m else ""


def message(line, headers, body=""):
    if body:
        headers.append(("Content-Type", "application/sdp"))
    headers.extend(
        [("User-Agent", "Relay/0.1"), ("Content-Length", str(len(body.encode())))]
    )
    return (
        line + "\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers) + "\r\n" + body
    ).encode()


def parse(data):
    head, sep, body = data.partition(b"\r\n\r\n")
    require(sep and len(data) < 16384 and b"\0" not in data, "SIP frame")
    first, *lines = head.decode().split("\r\n")
    h = Message()
    for line in lines:
        key, _, val = line.partition(":")
        require(_ and "\n" not in val and "\r" not in val, "Malformed header")
        key = {
            "f": "From",
            "t": "To",
            "v": "Via",
            "i": "Call-ID",
            "m": "Contact",
            "l": "Content-Length",
            "c": "Content-Type",
        }.get(key.lower(), key)
        h[key] = val.strip()
    for k in ["Via", "From", "To", "Call-ID", "CSeq"]:
        require(h[k] and (k == "Via" or len(h.get_all(k)) == 1), "Missing header")
    require(int(h.get("Content-Length", len(body))) == len(body), "Length")
    return first, h, body.decode()


def offer(body, addr, allow=()):
    desc = re.search(r"(?m)^m=audio (\d+) RTP/AVP ([\d ]+)", body)
    require(desc and 1024 <= int(desc[1]) <= 65535, "Audio port")
    pts = desc[2].split()
    codec = next((int(p) for p in pts if p in ["0", "8"]), None)
    require(codec is not None, "Offer PCMU or PCMA")
    ip = addr[0]
    loc = re.search(r"(?m)^c=IN IP4 ([\d.]+)", body)
    if (
        loc
        and loc[1] != ip
        and any(ipaddress.ip_address(loc[1]) in network for network in allow)
    ):
        ip = loc[1]
    event = re.search(r"(?im)^a=rtpmap:(\d+) telephone-event/8000", body)
    pt = (
        int(event[1])
        if event and event[1] in pts and 96 <= int(event[1]) <= 127
        else None
    )
    return (ip, int(desc[1])), codec, pt


class RTP(asyncio.DatagramProtocol):
    def __init__(self, leg):
        self.leg = leg
        self.addr = None
        self.last = self.ssrc = self.digit = None
        self.pt = 0
        self.event = 101
        self.seq, self.tick, self.source = struct.unpack("!HII", os.urandom(10))
        self.sock = None

    async def open(self):
        sip = self.leg.sip
        for _ in range(sip.count):
            p = sip.next_port()
            try:
                (
                    self.sock,
                    _,
                ) = await asyncio.get_running_loop().create_datagram_endpoint(
                    lambda: self, local_addr=(sip.bind, p)
                )
                self.port = p
                return
            except OSError:
                pass
        raise ValueError("No RTP ports")

    def remote(self, sdp):
        self.addr, self.pt, self.event = offer(sdp, self.leg.addr, self.leg.allowed)
        self.last = None
        self.leg.hold = bool(
            re.search(r"(?m)^a=(?:sendonly|inactive)|^c=IN IP4 0\.0\.0\.0", sdp)
        )

    def description(self, both=False):
        ip = self.leg.sip.ip
        codecs = [0, 8] if both else [self.pt]
        pts = " ".join(map(str, codecs + ([self.event] if self.event else [])))
        r = [
            "v=0",
            f"o=relay {self.source} {self.leg.version} IN IP4 {ip}",
            "s=Relay",
            f"c=IN IP4 {ip}",
            "t=0 0",
            f"m=audio {self.port} RTP/AVP {pts}",
        ]
        for pt in codecs:
            r.append(f"a=rtpmap:{pt} " + ("PCMA" if pt else "PCMU") + "/8000")
        if self.event:
            r += [
                f"a=rtpmap:{self.event} telephone-event/8000",
                f"a=fmtp:{self.event} 0-15",
            ]
        return "\r\n".join(
            r + ["a=ptime:20", "a=inactive" if self.leg.hold else "a=sendrecv", ""]
        )

    def datagram_received(self, data, addr):
        if (
            self.leg.closed
            or not self.leg.accepted
            or not self.addr
            or addr != self.addr
            or len(data) > 2048
        ):
            return
        span = lib.relay_rtp(data, len(data))
        if not span:
            return
        _, pt, seq, ts, ssrc = struct.unpack_from("!BBHII", data)
        pt &= 127
        if pt not in (self.pt, self.event):
            return
        if (
            self.ssrc == ssrc
            and self.last is not None
            and not lib.relay_newer(self.last, seq)
        ):
            return
        self.last, self.ssrc = seq, ssrc
        payload = data[span >> 16 :][: span & 65535]
        if pt == self.event:
            if len(payload) >= 4 and payload[0] < 16 and self.digit != (ts, payload[0]):
                self.digit = (ts, payload[0])
                self.leg.call.dtmf(self.leg, "0123456789*#ABCD"[payload[0]])
        elif not self.leg.hold and len(payload) <= 960:
            self.leg.audio.add(
                (audioop.alaw2lin if pt else audioop.ulaw2lin)(payload, 2)
            )

    def send(self, pcm):
        if not self.addr or not self.sock:
            return
        enc = audioop.lin2alaw if self.pt else audioop.lin2ulaw
        self.sock.sendto(
            struct.pack("!BBHII", 128, self.pt, self.seq, self.tick, self.source)
            + enc(pcm, 2),
            self.addr,
        )
        self.seq = (self.seq + 1) % 65536
        self.tick = (self.tick + 160) % 4294967296

    def close(self):
        if self.sock:
            self.sock.close()


class SipLeg(Leg):
    def __init__(self, sip, who, addr, uri="", req=None, carrier=False):
        super().__init__(who)
        self.sip, self.addr, self.uri, self.req = sip, addr, uri, req
        self.allowed = sip.allowed if carrier else ()
        self.rtp = RTP(self)
        self.id = req.h["Call-ID"] if req else uid() + "@" + sip.ip
        self.tag = token()
        self.branch = "z9hG4bK" + token()
        self.seq = 1
        self.hops = 68
        self.version = 1
        self.ack = self.final = None
        self.trying = False
        self.contact = f"<sip:relay@{sip.domain}>"
        if req:
            self.local = req.h["To"] + ";tag=" + self.tag
            self.remote = req.h["From"]
            self.uri = uri_of(req.h["Contact"] or "") or uri_of(self.remote)
            self.contact = f"<sip:{number(req.uri)}@{sip.domain}>"

    async def open(self):
        await self.rtp.open()
        if self.closed:
            self.rtp.close()
            return
        self.sip.legs[self.id, self.addr] = self

    def request(self, method, sdp="", cancel=False):
        initial = method in ("CANCEL", "INVITE") or cancel
        branch = self.branch if initial else "z9hG4bK" + token()
        seq = self.seq + (1 if method in ("BYE", "INFO") else 0)
        if method == "INFO":
            self.seq += 1
        h = [
            ("Via", f"SIP/2.0/UDP {self.sip.domain};branch={branch};rport"),
            ("Max-Forwards", str(self.hops)),
            ("From", self.local),
            ("To", self.original_to if method == "CANCEL" else self.remote),
            ("Call-ID", self.id),
            ("CSeq", f"{seq} {method}"),
            ("Contact", self.contact),
        ]
        data = message(f"{method} {self.uri} SIP/2.0", h, sdp)
        self.sip.send(data, self.addr)
        return data

    def ring(self, caller):
        self.original_to = self.remote = f"<{self.uri}>"
        self.local = f"<sip:{caller}@{self.sip.domain}>;tag={self.tag}"
        self.contact = f"<sip:{caller}@{self.sip.domain}>"
        self.inv = self.request("INVITE", self.rtp.description(True))
        asyncio.create_task(self.retry(False))

    async def retry(self, incoming):
        for wait in (0.5, 1, 2, 4, 4, 4, 4, 4, 4, 4):
            await asyncio.sleep(wait)
            if self.closed or (
                self.ack if incoming else self.trying or self.ready.is_set()
            ):
                return
            self.sip.send(self.final if incoming else self.inv, self.addr)
        if incoming and not self.ack and not self.closed:
            self.close("No ACK")
            self.call.left(self)

    def response(self, code, h, body):
        if (
            self.req
            or h["CSeq"] != "1 INVITE"
            or tag(h["From"]) != self.tag
            or self.branch not in h["Via"]
        ):
            return
        self.trying = True
        if code < 200:
            return
        if self.ack:
            self.sip.send(self.ack, self.addr)
            return
        self.remote = h["To"]
        if code < 300:
            self.uri = uri_of(h["Contact"] or "") or self.uri
        self.ack = self.request("ACK", cancel=code >= 300)
        if code >= 300:
            self.remote_end("Busy" if code == 486 else "Rejected")
            return
        if self.closed:
            self.request("BYE")
            return
        super().answer()
        try:
            self.rtp.remote(body)
        except ValueError:
            self.request("BYE")
            self.remote_end("Media mismatch")

    def answer(self):
        if self.accepted:
            return
        super().answer()
        if self.req:
            self.final = self.req.reply(
                200, self.tag, self.rtp.description(), [("Contact", self.contact)]
            )
            asyncio.create_task(self.retry(True))

    def send(self, pcm):
        self.rtp.send(pcm)

    def digit(self, d):
        pt = self.rtp.event
        if not pt or not self.rtp.addr:
            return
        r = self.rtp
        for i in range(6):
            payload = struct.pack(
                "!BBH",
                "0123456789*#ABCD".index(d),
                10 + (128 if i >= 3 else 0),
                min(640, 160 * (i + 1)),
            )
            r.sock.sendto(
                struct.pack(
                    "!BBHII", 128, pt + (128 if i == 0 else 0), r.seq, r.tick, r.source
                )
                + payload,
                r.addr,
            )
            r.seq = (r.seq + 1) % 65536

    def close(self, reason):
        if not self.closed:
            if self.accepted:
                self.request("BYE")
            elif self.req:
                self.req.reply(STATUS.get(reason, 480), self.tag)
            elif hasattr(self, "inv"):
                self.request("CANCEL")
        super().close(reason)
        self.rtp.close()

        def forget():
            if self.sip.legs.get((self.id, self.addr)) is self:
                self.sip.legs.pop((self.id, self.addr), None)

        asyncio.get_running_loop().call_later(32, forget)


class Request:
    def __init__(self, sip, addr, first, h):
        self.sip, self.addr, self.h = sip, addr, h
        self.method, self.uri, _ = first.split()
        self.key = addr, h["Call-ID"], h["CSeq"], h["Via"], self.method

    def reply(self, code, local="", body="", extra=None):
        h = self.h
        to = h["To"]
        if not tag(to) and code > 100:
            to += ";tag=" + (local or token())
        via = (
            re.sub(r";rport(?=;|$)", f";rport={self.addr[1]}", h["Via"])
            + ";received="
            + self.addr[0]
        )
        headers = (
            [("Via", via)]
            + [("Via", v) for v in h.get_all("Via")[1:]]
            + [
                ("From", h["From"]),
                ("To", to),
                ("Call-ID", h["Call-ID"]),
                ("CSeq", h["CSeq"]),
            ]
        )
        data = message(f"SIP/2.0 {code} {REASONS[code]}", headers + (extra or []), body)
        self.sip.cache[self.key] = (time.monotonic() + 32, data)
        self.sip.send(data, self.addr)
        return data


class SIP(asyncio.DatagramProtocol):
    def __init__(self, pbx, bind, ip, port, start=24000, count=128):
        self.pbx, self.bind, self.ip, self.port, self.start, self.count = (
            pbx,
            bind,
            ip,
            port,
            start,
            count,
        )
        self.pos = 0
        self.allowed = [
            ipaddress.ip_network(n.strip())
            for n in os.getenv("RELAY_CARRIER_MEDIA", "").split(",")
            if n
        ]
        self.reg, self.legs, self.cache, self.challenges, self.hits = {}, {}, {}, {}, {}
        self.probes = {}

    async def listen(self):
        self.sock, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: self, local_addr=(self.bind, self.port)
        )
        self.port = self.sock.get_extra_info("sockname")[1]
        self.domain = f"{self.ip}:{self.port}"

    def next_port(self):
        self.pos = (self.pos + 1) % self.count
        return self.start + self.pos * 2

    def send(self, data, addr):
        self.sock.sendto(data, addr)

    def get(self, t, n):
        r = self.reg.get((t, n))
        if r and r[2] > time.monotonic():
            return r
        self.reg.pop((t, n), None)

    def clean(self):
        tm = time.monotonic()
        for d in [self.cache, self.challenges, self.hits]:
            for k in list(d):
                if d[k][0] < tm:
                    del d[k]
        for k in list(self.reg):
            self.get(*k)

    def authenticate(self, t, r):
        h = r.h
        realm = self.pbx.db.realm(t)
        n = number(h["From"])
        x = self.pbx.db.get(t, "extension", n)
        val = h.get("Authorization", "")
        if val.startswith("Digest ") and x and x["enabled"]:
            fields = parse_keqv_list(parse_http_list(val[7:]))
            nonce = fields.get("nonce", "")
            item = self.challenges.get((t, n, r.addr, nonce))
            alg = fields.get("algorithm", "MD5").upper()
            if (
                item
                and item[0] > time.monotonic()
                and fields.get("username") == n
                and fields.get("realm") == realm
                and fields.get("uri") == r.uri
                and fields.get("qop") == "auth"
                and re.fullmatch("[a-fA-F0-9]{8}", fields.get("nc", ""))
                and int(fields["nc"], 16) > item[1]
                and fields.get("cnonce")
            ):
                ha = x["_ha"] if alg == "SHA-256" else ""
                func = digest
                if alg == "MD5" and os.getenv("RELAY_LEGACY_MD5") == "1":
                    ha = x.get("_md5", "")
                    func = lambda s: hashlib.md5(s.encode()).hexdigest()
                expected = func(
                    ":".join(
                        [
                            ha,
                            nonce,
                            fields["nc"],
                            fields["cnonce"],
                            "auth",
                            func(r.method + ":" + r.uri),
                        ]
                    )
                )
                if ha and hmac.compare_digest(expected, fields.get("response", "")):
                    item[1] = int(fields["nc"], 16)
                    return n
        if len(self.challenges) > 4096:
            r.reply(503)
            return
        nonce = token(20)
        self.challenges[t, n, r.addr, nonce] = [time.monotonic() + 120, 0]
        algs = ["SHA-256"] + (["MD5"] if os.getenv("RELAY_LEGACY_MD5") == "1" else [])
        r.reply(
            401,
            extra=[
                (
                    "WWW-Authenticate",
                    f'Digest realm="{realm}", nonce="{nonce}", algorithm={alg}, qop="auth"',
                )
                for alg in algs
            ],
        )

    async def probe(self, addr):
        if not permitted_ip(addr[0]) or addr in ((self.ip, self.port), (self.bind, self.port)):
            return "Unknown"
        ident, branch, localtag = uid(), "z9hG4bK" + token(), token()
        f = asyncio.get_running_loop().create_future()
        self.probes[ident, addr] = f, branch, localtag
        uri = f"sip:relay@{addr[0]}:{addr[1]}"
        headers = [("Via", f"SIP/2.0/UDP {self.domain};branch={branch};rport"),
                   ("From", f"<sip:relay@{self.domain}>;tag={localtag}"),
                   ("To", f"<{uri}>"), ("Call-ID", ident), ("CSeq", "1 OPTIONS"),
                   ("Max-Forwards", "5"), ("Contact", f"<sip:relay@{self.domain}>")]
        try:
            self.send(message(f"OPTIONS {uri} SIP/2.0", headers), addr)
            return await asyncio.wait_for(f, 2)
        except (asyncio.TimeoutError, OSError):
            return "Down"
        finally:
            self.probes.pop((ident, addr), None)

    def datagram_received(self, data, addr):
        if data in (b"\r\n", b"\r\n\r\n") or addr[1] < 1024:
            return
        try:
            tm = time.monotonic()
            hit = self.hits.get(addr[0])
            if not hit or hit[0] < tm:
                if len(self.hits) > 2048:
                    return
                hit = self.hits[addr[0]] = [tm + 1, 0]
            hit[1] += 1
            if hit[1] > 120:
                return
            first, h, body = parse(data)
            leg = self.legs.get((h["Call-ID"], addr))
            if first.startswith("SIP/2.0 "):
                probe = self.probes.get((h["Call-ID"], addr))
                if probe and h["CSeq"] == "1 OPTIONS" and probe[1] in h["Via"] and tag(h["From"]) == probe[2]:
                    code = int(first.split()[1])
                    if code >= 200 and not probe[0].done():
                        probe[0].set_result("Up" if code < 400 or code in (401, 403, 405, 407) else "Down")
                if leg:
                    leg.response(int(first.split()[1]), h, body)
                return
            r = Request(self, addr, first, h)
            m = r.method
            if not re.fullmatch(r"[0-9]+\s+" + re.escape(m), h["CSeq"]):
                return
            cache = self.cache.get(r.key)
            if cache and cache[0] > tm:
                self.send(cache[1], addr)
                return
            if len(self.cache) > 8192:
                return
            if m == "OPTIONS":
                r.reply(
                    200,
                    extra=[
                        ("Allow", "INVITE, ACK, CANCEL, BYE, REGISTER, OPTIONS, INFO")
                    ],
                )
                return
            if m == "CANCEL":
                if (
                    leg
                    and leg.req
                    and not leg.closed
                    and not leg.accepted
                    and leg.req.h["Via"] == h["Via"]
                    and tag(leg.remote) == tag(h["From"])
                ):
                    r.reply(200, leg.tag)
                    leg.req.reply(487, leg.tag)
                    leg.remote_end("Cancelled")
                else:
                    r.reply(481)
                return
            if m in ["ACK", "BYE", "INFO"] or (m == "INVITE" and tag(h["To"])):
                if (
                    not leg
                    or leg.closed
                    or tag(h["To"]) != leg.tag
                    or tag(h["From"]) != tag(leg.remote)
                ):
                    if m != "ACK":
                        r.reply(481)
                    return
                if m == "ACK":
                    leg.ack = True
                elif m == "BYE":
                    r.reply(200)
                    leg.remote_end()
                elif m == "INFO":
                    d = re.search(r"Signal\s*=\s*([0-9#*])", body, re.I)
                    if d:
                        leg.call.dtmf(leg, d[1])
                    r.reply(200)
                else:
                    try:
                        leg.rtp.remote(body)
                    except ValueError:
                        r.reply(488)
                        return
                    leg.version += 1
                    r.reply(
                        200, leg.tag, leg.rtp.description(), [("Contact", leg.contact)]
                    )
                return
            if m not in ["REGISTER", "INVITE"]:
                r.reply(501)
                return
            dest = number(r.uri)
            if m == "INVITE" and (
                not re.fullmatch(DIAL, dest) or leg or not tag(h["From"])
            ):
                r.reply(400)
                return
            if m == "INVITE":
                hops = h.get("Max-Forwards", "69")
                if not hops.isdecimal() or len(hops) > 3:
                    r.reply(400)
                    return
                if int(hops) <= 1:
                    r.reply(483)
                    return
            t = "main"
            host = (
                r.uri.split("@")[-1]
                .removeprefix("sip:")
                .split(":")[0]
                .split(";")[0]
                .lower()
            )
            if host.endswith(".relay"):
                t = host[:-6]
            trunk = None
            ingress = None
            db = self.pbx.db
            if m == "INVITE":
                for w in db.tenants():
                    did = db.get(w["id"], "did", dest)
                    if did and did["enabled"]:
                        tr = db.get(w["id"], "trunk", did["trunk"])
                        if (
                            tr
                            and tr["enabled"]
                            and tr["inbound"]
                            and (tr["host"], tr["port"]) == addr
                        ):
                            t, trunk = w["id"], tr
                            break
            if m == "INVITE" and not trunk:
                match = available_ingress(db, addr, dest)
                if match:
                    t, ingress = match
            if trunk or ingress:
                n = number(h["From"]) or "anonymous"
                if len(n) > 16:
                    n = "anonymous"
            else:
                n = self.authenticate(t, r)
                if not n:
                    return
            if m == "REGISTER":
                if n != number(h["To"]):
                    r.reply(403)
                    return
                contact = h.get("Contact", "")
                ex = re.search(r";expires=(\d+)", contact, re.I)
                ttl = min(3600, max(0, int(ex[1] if ex else h.get("Expires", "600"))))
                if not ttl:
                    self.reg.pop((t, n), None)
                elif contact:
                    uri = uri_of(contact)
                    if not uri:
                        r.reply(400)
                        return
                    self.reg[t, n] = addr, uri, tm + ttl
                self.pbx.mark_idle(t, n)
                r.reply(
                    200,
                    extra=(
                        [
                            (
                                "Contact",
                                re.sub(";expires=[0-9]+", "", contact, flags=re.I)
                                + f";expires={ttl}",
                            )
                        ]
                        if contact and ttl
                        else []
                    )
                    + [("Expires", str(ttl))],
                )
                return
            a = SipLeg(self, n, addr, req=r, carrier=bool(trunk or ingress))
            try:
                a.rtp.remote(body)
            except ValueError:
                r.reply(488)
                return
            a.hops = min(69, int(hops)) - 1
            r.reply(100)
            self.legs[a.id, addr] = a
            self.pbx.start(t, a, dest, "inbound" if trunk or ingress else "internal", ingress=ingress)
        except (
            ValueError,
            IndexError,
            KeyError,
            TypeError,
            UnicodeError,
            OverflowError,
            AttributeError,
        ):
            return
