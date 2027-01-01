"""Network tests use loopback only. No external SIP, credentials or billable API traffic."""

import asyncio, os, re, socket, struct, tempfile, unittest, wave, base64
from unittest.mock import patch
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCConfiguration
from store import Store, digest
from server import Server
from switch import Switch
from media import cost, lib, mix, BEEP, Downlink
from sip import parse, message, token

P = "xUq2meFx83XTest!"
HOST = "127.0.0.1"


def udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((HOST, 0))
    s.setblocking(False)
    return s


class UA:
    def __init__(self, n, pbx):
        self.n = n
        self.sip, self.rtp = udp(), udp()
        self.host = f"127.0.0.1:{self.sip.getsockname()[1]}"
        self.uri = f"sip:{n}@{self.host}"
        self.peer = (HOST, pbx.sip.port)
        self.loop = asyncio.get_running_loop()
        self.remote = None
        self.num = 0
        self.sdp = f"v=0\r\no=ua 1 1 IN IP4 127.0.0.1\r\ns=test\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\nm=audio {self.rtp.getsockname()[1]} RTP/AVP 0 101\r\na=rtpmap:101 telephone-event/8000\r\n"

    async def recv(self, prefix):
        for _ in range(8):
            packet, _ = await asyncio.wait_for(
                self.loop.sock_recvfrom(self.sip, 16384), 2
            )
            first, h, body = parse(packet)
            if first.startswith(prefix):
                if body:
                    self.remote = (HOST, int(re.search(r"m=audio (\d+)", body)[1]))
                return h
        raise AssertionError("Missing " + prefix)

    def request(self, m, uri, other, auth="", branch=None):
        if m != "ACK":
            self.num += 1
        h = [
            (
                "Via",
                f"SIP/2.0/UDP {self.host};branch=z9hG4bK"
                + (branch or token())
                + ";rport",
            ),
            ("From", self.local),
            ("To", other),
            ("Call-ID", self.id),
            ("CSeq", str(self.num) + " " + m),
            ("Contact", "<" + self.uri + ">"),
        ]
        if auth:
            h.append(("Authorization", auth))
        self.sip.sendto(
            message(m + " " + uri + " SIP/2.0", h, self.sdp if m == "INVITE" else ""),
            self.peer,
        )

    async def dial(self, m="REGISTER", dest="", password=P, trusted=False):
        self.id = token()
        self.local = f"<sip:{self.n}@main.relay>;tag=" + token()
        self.other = f"<sip:{dest or self.n}@main.relay>"
        self.target = "sip:" + (dest + "@" if dest else "") + "main.relay"
        self.request(m, self.target, self.other)
        if trusted:
            return
        h = await self.recv("SIP/2.0 401")
        nonce = re.search(r'nonce="([^"]+)"', h["WWW-Authenticate"])[1]
        d = digest(
            digest(self.n + ":main.relay:" + password)
            + ":"
            + nonce
            + ":00000001:aabbcc:auth:"
            + digest(m + ":" + self.target)
        )
        auth = f'Digest username="{self.n}", realm="main.relay", nonce="{nonce}", uri="{self.target}", qop=auth, nc=00000001, cnonce="aabbcc", algorithm=SHA-256, response="{d}"'
        self.request(m, self.target, self.other, auth)
        if m == "REGISTER":
            await self.recv("SIP/2.0 " + ("200" if password == P else "401"))

    async def accept(self):
        i = await self.recv("INVITE ")
        self.id = i["Call-ID"]
        self.other = i["From"]
        self.local = i["To"] + ";tag=" + token()
        self.target = i["Contact"].strip("<>")
        h = [(k, i[k]) for k in ("Via", "From", "Call-ID", "CSeq")] + [
            ("To", self.local),
            ("Contact", "<" + self.uri + ">"),
        ]
        self.sip.sendto(message("SIP/2.0 200 OK", h, self.sdp), self.peer)
        await self.recv("ACK ")

    async def answered(self):
        h = await self.recv("SIP/2.0 200")
        self.other = h["To"]
        self.target = h["Contact"].strip("<>")
        self.request("ACK", self.target, self.other)

    async def hangup(self):
        self.request("BYE", self.target, self.other)
        await self.recv("SIP/2.0 200")
        await asyncio.sleep(0.12)

    def send(self, byte, seq=10, dtmf=False):
        self.rtp.sendto(
            struct.pack("!BBHII", 128, 101 if dtmf else 0, seq, 160 * seq, 77)
            + (bytes([byte, 138, 2, 128]) if dtmf else bytes([byte]) * 160),
            self.remote,
        )

    async def hear(self, expected):
        for _ in range(80):
            pkt, _ = await asyncio.wait_for(self.loop.sock_recvfrom(self.rtp, 2000), 1)
            if pkt[12:] == bytes([expected]) * 160:
                return
        raise AssertionError("RTP not received")

    def close(self):
        self.rtp.close()
        self.sip.close()


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 4
        self.env = patch.dict(
            os.environ,
            {
                "RELAY_MAX_CALLS": "32",
                "RELAY_PAID_LIMIT": "3600",
                "RELAY_PSTN": "0",
                "RELAY_STUN": "",
                "RELAY_CARRIER_MEDIA": "",
                "RELAY_ORIGIN": "",
                "RELAY_TRANSLATE_KEY": "",
                "RELAY_IP_FORWARD": "0",
                "RELAY_FORWARD_NETWORKS": "",
                "RELAY_AI_ALLOW_LOCAL": "0",
                "RELAY_AI_HOSTS": "",
            },
        )
        self.env.start()
        self.temp = tempfile.TemporaryDirectory()
        self.db = Store(self.temp.name, P)
        self.p = Switch(self.db, port=0, rtp=34000)
        self.web = TestClient(TestServer(Server(self.p).app))
        await self.web.start_server()
        self.a, self.b, self.c = [UA(i, self.p) for i in ["101", "102", "103"]]
        with self.db.conn:
            for ua in [self.a, self.b, self.c]:
                self.db.save(
                    "main",
                    "extension",
                    dict(id=ua.n, password=P, mailbox=False, outbound=True),
                )

    async def asyncTearDown(self):
        await self.web.close()
        for ua in [self.a, self.b, self.c]:
            ua.close()
        self.temp.cleanup()
        self.env.stop()

    def save(self, k, i, **kw):
        with self.db.conn:
            self.db.save("main", k, dict(id=i, **kw))

    async def connect(self, dest="102"):
        await self.b.dial()
        await self.a.dial("INVITE", dest)
        await self.b.accept()
        await self.a.answered()

    async def test_sip_registration_forward_audio_bye_and_record(self):
        self.save("forward", "104", target="102")
        with self.db.conn:
            self.db.save("main", "extension", dict(id="102", record=True), True)
        await self.connect("104")
        self.a.send(32, 65535)
        self.a.send(33, 0)
        self.b.send(60)
        await self.b.hear(32)
        await self.b.hear(33)
        await self.a.hear(60)
        await self.a.hangup()
        await self.b.recv("BYE ")
        self.assertFalse(self.p.lines)
        row = self.db.logs("main", "cdr")[0]
        self.assertEqual((row["target"], row["state"]), ("102", "Answered"))
        with wave.open(str(self.db.dir / row["recording"])) as w:
            self.assertGreater(w.getnframes(), 0)

    async def test_wrong_password_and_no_external_by_default(self):
        await self.b.dial(password="incorrect")
        self.assertFalse(self.p.sip.reg)
        await self.a.dial("INVITE", "+12025550100")
        await self.a.recv("SIP/2.0 403")

    async def test_loop_rejection(self):
        self.save("forward", "104", target="105")
        self.save("forward", "105", target="104")
        await self.a.dial("INVITE", "104")
        await self.a.recv("SIP/2.0 480")
        self.assertEqual(self.db.logs("main", "cdr")[0]["state"], "Routing loop")

    def carrier(self):
        self.save(
            "trunk",
            "east",
            host=HOST,
            port=self.b.sip.getsockname()[1],
            caller="+12025550100",
            inbound=True,
            outbound=True,
        )
        self.save("rate", "+1", price=0.06, block=60, trunk="east")
        self.save("did", "+12025550100", trunk="east", target="103")

    async def test_carrier_routing_and_rating(self):
        self.carrier()
        self.p.pstn = True
        await self.a.dial("INVITE", "+12025550144")
        await self.a.recv("SIP/2.0 480")
        with self.db.conn:
            self.db.adjust("main", 100000, "Test payment")
        await self.a.dial("INVITE", "+12025550144")
        await self.b.accept()
        await self.a.answered()
        self.assertEqual(self.db.tenants()[0]["held"], 60000)
        await self.a.hangup()
        self.assertEqual(self.db.tenants()[0]["balance"], 40000)
        self.assertEqual(self.db.tenants()[0]["held"], 0)
        self.assertEqual(self.db.logs("main", "cdr")[0]["amount"], 60000)

    async def test_inbound_carrier_did(self):
        self.carrier()
        await self.c.dial()
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.c.accept()
        await self.b.answered()
        self.c.send(48)
        await self.b.hear(48)
        await self.b.hangup()
        self.assertEqual(self.db.logs("main", "cdr")[0]["direction"], "inbound")

    async def test_ivr_queue_transfer(self):
        self.save("queue", "600", members="102", mode="simultaneous")
        self.save("ivr", "500", options="1=600")
        await self.b.dial()
        await self.c.dial()
        await self.a.dial("INVITE", "500")
        await self.a.answered()
        self.a.send(1, dtmf=True)
        await self.b.accept()
        await asyncio.sleep(0.08)
        c = next(iter(self.p.calls.values()))
        c.action("hold", {})
        self.assertTrue(c.hold)
        c.action("hold", {})
        c.action("transfer", {"target": "103"})
        await self.c.accept()
        await asyncio.sleep(0.1)
        self.c.send(48)
        await self.a.hear(48)
        await self.a.hangup()

    async def test_conference(self):
        for ua in (self.a, self.b, self.c):
            await ua.dial("INVITE", "700")
            await ua.answered()
        self.a.send(40)
        await self.b.hear(40)
        await self.c.hear(40)
        for ua in (self.a, self.b, self.c):
            await ua.hangup()

    async def test_voicemail(self):
        self.save("extension", "105", password=P)
        await self.a.dial("INVITE", "105")
        await self.a.answered()
        await asyncio.sleep(0.4)
        self.a.send(40)
        await asyncio.sleep(0.1)
        await self.a.hangup()
        row = self.db.logs("main", "cdr")[0]
        self.assertEqual(row["mailbox"], "105")
        self.assertTrue((self.db.dir / (row["id"] + "-mail.wav")).exists())

    async def login(self, user="admin"):
        if user.isdigit():
            from access import ROOT, save_member

            with self.db.conn:
                save_member(
                    self.db,
                    "main",
                    ROOT,
                    dict(
                        id=user + "@example.com",
                        name=user,
                        password=P,
                        grants=["manual", "lead.write", "history"],
                        numbers=[user],
                        line=user,
                        campaigns=["*"],
                    ),
                )
            user += "@example.com"
        r = await self.web.post("/api/login", json=dict(user=user, password=P))
        self.assertEqual(r.status, 200, await r.text())

    async def test_session_roles_isolation_and_csv(self):
        self.assertEqual((await self.web.get("/api/state")).status, 401)
        await self.login()
        r = await self.web.post(
            "/api/tenant", json=dict(id="other", name="Other", credit=0)
        )
        self.assertEqual(r.status, 200)
        self.assertEqual(
            (await (await self.web.get("/api/state?t=other")).json())["extension"], []
        )
        self.assertEqual(
            (
                await self.web.post(
                    "/api/save", json=dict(kind="campaign", id="followup")
                )
            ).status,
            200,
        )
        r = await self.web.post(
            "/api/import",
            json=dict(
                campaign="followup",
                rows=[dict(name="Taylor", number="102", consent=True)],
            ),
        )
        self.assertEqual(r.status, 200)
        lead = self.db.rows("main", "lead")[0]
        await self.login("101")
        self.assertEqual(
            (await self.web.post("/api/adjust", json={"amount": 1})).status, 403
        )
        r = await self.web.get("/api/state?t=other")
        self.assertNotIn("_ha", await r.text())
        self.assertEqual((await r.json())["t"], "main")
        r = await self.web.post(
            "/api/disposition", json=dict(id=lead["id"], status="Do not call")
        )
        self.assertEqual(r.status, 200)
        self.assertTrue(self.db.get("main", "dnc", "102"))

    async def test_webrtc_to_sip(self):
        # Test-only ICE gathering on loopback, even in a network namespace without NIC discovery.
        loopback = patch("aioice.ice.get_host_addresses", return_value=["127.0.0.1"])
        loopback.start()
        self.addCleanup(loopback.stop)
        await self.login("101")
        await self.b.dial()
        pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        src = Downlink()
        pc.addTrack(src)
        try:
            async with self.web.ws_connect("/api/phone") as ws:
                await pc.setLocalDescription(await pc.createOffer())
                await ws.send_json(dict(type="offer", sdp=pc.localDescription.sdp))
                answer = await ws.receive_json(timeout=3)
                await pc.setRemoteDescription(
                    RTCSessionDescription(sdp=answer["sdp"], type="answer")
                )
                await asyncio.sleep(0.4)
                self.assertEqual(pc.connectionState, "connected")
                await ws.send_json(dict(type="ready"))
                await ws.send_json(dict(type="call", number="102"))
                await self.b.accept()
                for event in ("outgoing", "connected"):
                    msg = await ws.receive_json(timeout=2)
                    while msg["type"] == "desk":
                        msg = await ws.receive_json(timeout=2)
                    self.assertEqual(msg["type"], event)
                src.queue.add(BEEP * 15)
                for _ in range(50):
                    pkt, _ = await asyncio.wait_for(
                        self.b.loop.sock_recvfrom(self.b.rtp, 2000), 1
                    )
                    if len(set(pkt[12:])) > 10:
                        break
                else:
                    self.fail("No browser audio")
                await ws.send_json(dict(type="end"))
                await self.b.recv("BYE ")
        finally:
            await pc.close()

    async def test_translation_transport(self):
        async def mock(r):
            ws = web.WebSocketResponse()
            await ws.prepare(r)
            item = await ws.receive_json()
            lang = item["session"]["audio"]["output"]["language"]
            await ws.send_json(dict(type="session.updated"))
            async for msg in ws:
                x = msg.json()
                self.assertEqual(x["type"], "session.input_audio_buffer.append")
                self.assertTrue(base64.b64decode(x["audio"]))
                await ws.send_json(
                    dict(type="session.output_transcript.delta", delta=lang)
                )
                await ws.send_json(
                    dict(type="session.output_audio.delta", delta=x["audio"])
                )
            return ws

        app = web.Application()
        app.router.add_get("/", mock)
        async with TestServer(app) as fake:
            os.environ.update(
                RELAY_TRANSLATE_URL=str(fake.make_url("/")).replace("http:", "ws:"),
                RELAY_TRANSLATE_KEY="test",
            )
            self.p.ai = True
            await self.connect()
            call = next(iter(self.p.calls.values()))
            call.action("translate", {"consent": True, "from": "en", "to": "es"})
            for i in range(12):
                self.a.send(40, i)
            await self.b.hear(40)
            await asyncio.sleep(0.12)
            self.assertTrue(call.ai.text[0].startswith("es"))
            self.assertTrue(call.ai.text[1].startswith("en"))
            await self.a.hangup()

    def test_native(self):
        self.assertEqual(cost(61, 100000, 60), 200000)
        self.assertEqual(lib.relay_rtp(b"\0" * 100, 100), 0)
        self.assertEqual(mix(b"\xff\x7f" * 160, b"\x01\x00" * 160), b"\xff\x7f" * 160)

    async def test_panel_config_and_restricted_audio(self):
        await self.login()
        for path in (
            "/",
            "/app.css",
            "/app.js",
            "/icons.js",
            "/brand.svg",
            "/inter.woff2",
        ):
            self.assertEqual((await self.web.get(path)).status, 200)
        ext = dict(
            kind="extension",
            id="104",
            name="East desk",
            password=P,
            timeout="20",
            lang="ja",
            mailbox=True,
        )
        res = await self.web.post("/api/save", json=ext)
        self.assertEqual(res.status, 200)
        self.assertNotIn(P, await res.text())
        state = await (await self.web.get("/api/state")).json()
        self.assertEqual(state["extension"][-1]["id"], "104")
        self.assertEqual(state["extension"][-1]["timeout"], 20)
        self.assertIsNone(
            (
                await (
                    await self.web.get(
                        "/api/state", params={"after": state["watermark"]}
                    )
                ).json()
            )["cdr"]
        )
        self.assertEqual(
            (await self.web.get("/api/audio/12345678901234567890-call.wav")).status, 403
        )
        self.assertEqual((await self.web.get("/api/export")).status, 200)
        self.assertEqual((await self.web.post("/api/logout", json={})).status, 200)
        self.assertEqual((await self.web.get("/api/state")).status, 401)

    async def test_campaign_suppression_and_credit_exclusion(self):
        self.carrier()
        self.p.pstn = True
        self.save("dnc", "+12025550142")
        with self.db.conn:
            self.db.adjust("main", 60000, "Credit")
        await self.a.dial("INVITE", "+12025550142")
        await self.a.recv("SIP/2.0 403")
        await self.a.dial("INVITE", "+12025550145")
        await self.b.accept()
        await self.a.answered()
        await self.c.dial("INVITE", "+12025550148")
        await self.c.recv("SIP/2.0 480")
        self.assertEqual(self.db.tenants()[0]["held"], 60000)
        await self.a.hangup()
        self.assertEqual(self.db.tenants()[0]["balance"], 0)

    async def test_caller_cancel(self):
        await self.b.dial()
        await self.a.dial("INVITE", "102")
        await self.b.recv("INVITE ")
        ringing = await self.a.recv("SIP/2.0 180")
        branch = re.search("branch=z9hG4bK([^; ]+)", ringing["Via"])[1]
        self.a.num -= 1
        self.a.request("CANCEL", self.a.target, self.a.other, branch=branch)
        await self.a.recv("SIP/2.0 200")
        await self.a.recv("SIP/2.0 487")
        await self.b.recv("CANCEL ")
        self.assertFalse(self.p.lines)

    async def test_tenant_local_registration(self):
        with self.db.conn:
            self.db.tenant("west", "West wing", 0)
            self.db.save(
                "west", "extension", dict(id="102", name="West phone", password=P)
            )
        await self.b.dial()
        self.assertEqual(self.p.status("main", "102"), "Available")
        self.assertEqual(self.p.status("west", "102"), "Offline")

    async def test_agent_cannot_reconfigure_calls(self):
        await self.login("103")
        await self.connect()
        key = next(iter(self.p.calls))
        res = await self.web.post("/api/control", json=dict(id=key, control="end"))
        self.assertEqual(res.status, 400)
        state = await (await self.web.get("/api/state")).json()
        self.assertEqual(state["calls"], [])
        await self.a.hangup()

    async def test_email_codes_disabled_unconfigured(self):
        await self.login()
        with patch.dict(os.environ, {"RELAY_SMTP_HOST": ""}):
            post = await self.web.post(
                "/api/member",
                json=dict(id="test@example.com", name="Reader", password=P, otp=True),
            )
            self.assertEqual(post.status, 400)
            self.assertFalse(self.db.rows("main", "member"))
        self.assertEqual(
            (
                await self.web.post("/api/login", json=dict(user="101", password=P))
            ).status,
            400,
        )

    async def test_email_code_verified_once_and_revoked(self):
        from access import save_member, ROOT

        account = dict(
            id="listener@example.com",
            name="Jane",
            password=P,
            otp=True,
            grants=["forward"],
            numbers=["101"],
        )
        with (
            patch.dict(
                os.environ,
                {
                    "RELAY_SMTP_HOST": "smtp.example.org",
                    "RELAY_SMTP_FROM": "pbx@example.org",
                },
            ),
            patch("access.send_code") as mail,
        ):
            with self.db.conn:
                save_member(self.db, "main", ROOT, account)
            r = await self.web.post(
                "/api/login", json=dict(user=account["id"].upper(), password=P)
            )
            challenge = await r.json()
            self.assertEqual(set(challenge), {"ticket"})
            self.assertEqual((await self.web.get("/api/state")).status, 401)
            self.assertEqual(
                (
                    await self.web.post(
                        "/api/login", json=dict(challenge, code="wrong")
                    )
                ).status,
                400,
            )
            req = dict(challenge, code=mail.call_args.args[-1])
            self.assertTrue(re.fullmatch(r"\d{6}", req["code"]))
            self.assertEqual((await self.web.post("/api/login", json=req)).status, 200)
            self.assertEqual((await self.web.post("/api/login", json=req)).status, 400)
            state = await (await self.web.get("/api/state")).json()
            self.assertTrue(state["me"]["verified"])
            with self.db.conn:
                save_member(
                    self.db, "main", ROOT, dict(account, edit=True, enabled=False)
                )
            self.assertEqual((await self.web.get("/api/state")).status, 401)

    async def test_delegation_and_resource_scope(self):
        await self.login()
        self.save("campaign", "other")
        self.save("forward", "102", target="103")
        acct = dict(
            name="Team",
            id="team@example.org",
            grants=["users.write", "forward.create", "forward.write"],
            numbers=["101"],
            password=P,
        )
        res = await self.web.post("/api/member", json=acct)
        self.assertEqual(res.status, 200, await res.text())
        await self.login(acct["id"])
        view = await (await self.web.get("/api/state")).json()
        self.assertEqual(view["options"]["numbers"], ["101"])
        self.assertFalse(
            any(
                view[k]
                for k in (
                    "ledger",
                    "campaign",
                    "forward",
                    "extension",
                    "audit",
                    "cdr",
                    "members",
                )
            )
        )
        self.assertNotIn("_pw", str(view))
        own = dict(kind="forward", id="101", target="102")
        for url, payload in [
            ("save", dict(own, id="102", edit=True)),
            ("delete", own),
            ("save", dict(own, target="+12025550124")),
            ("member", dict(acct, edit=True)),
            ("member", dict(acct, id="x@example.org", grants=["billing"])),
            (
                "member",
                dict(acct, id="x@example.org", grants=["forward"], numbers=["*"]),
            ),
            ("import", dict(campaign="other", rows=[])),
        ]:
            self.assertEqual(
                (await self.web.post("/api/" + url, json=payload)).status, 403, url
            )
        self.assertEqual((await self.web.get("/api/export")).status, 403)
        self.assertEqual((await self.web.get("/api/phone?ext=101")).status, 403)
        self.assertEqual((await self.web.post("/api/save", json=own)).status, 200)
        sub = dict(acct, id="sub@example.org", grants=["forward"])
        self.assertEqual((await self.web.post("/api/member", json=sub)).status, 200)
        await self.login(sub["id"])
        self.assertEqual(
            len((await (await self.web.get("/api/state")).json())["forward"]), 1
        )
        self.assertEqual(
            (await self.web.post("/api/save", json=dict(own, edit=True))).status, 403
        )
        self.assertEqual((await self.web.post("/api/member", json=acct)).status, 403)

    async def test_ring_list_and_fallback(self):
        self.save(
            "forward",
            "104",
            target="103",
            alternates="102",
            strategy="ordered",
            fallback="700",
        )
        await self.connect("104")
        await self.a.hangup()
        self.assertEqual(self.db.logs("main", "cdr")[0]["target"], "102")
        self.save("forward", "105", target="103", fallback="102")
        await self.a.dial("INVITE", "105")
        await self.b.accept()
        await self.a.answered()
        await self.a.hangup()
        self.assertEqual(self.db.logs("main", "cdr")[0]["target"], "102")

    def test_overnight_and_callback_clocks(self):
        from store import window, due_time

        rule = dict(zone="Asia/Kolkata", days="1", start=22, end=2, start_min=30)
        self.assertTrue(window(rule, due_time("2026-12-28T23:15:00+05:30")))
        self.assertTrue(window(rule, due_time("2026-12-29T01:00:00+05:30")))
        self.assertFalse(window(rule, due_time("2026-12-29T02:00:00+05:30")))
        self.assertFalse(window(rule, due_time("2026-12-28T01:30:00+05:30")))

    def agent(self, ext):
        from dialer import Desk
        from access import ROOT
        from types import SimpleNamespace
        from unittest.mock import Mock

        phone = SimpleNamespace(
            ext=ext, t="main", leg=None, ready=True, notify=Mock(), track=Downlink()
        )
        self.p.phones["main", ext] = phone
        d = Desk(self.p, phone, dict(ROOT, id=ext + "@example.org", campaigns=["help"]))
        d.command(dict(type="join", campaign="help"))
        d.command(dict(type="ready", auto=True))
        return d

    async def test_claim_callback_priority_and_consent(self):
        self.save("campaign", "help")
        self.save("campaign", "other")
        for i, kw in [
            ("a", {}),
            (
                "b",
                dict(
                    status="Callback",
                    due="2020-01-01T00:00:00Z",
                    owner="101@example.org",
                ),
            ),
            ("c", dict(status="Callback", due="2099-01-01T00:00:00Z")),
        ]:
            self.save(
                "lead",
                i,
                campaign="help",
                number="102" if i != "a" else "103",
                consent=True,
                **kw,
            )
        one = self.agent("101")
        two = self.agent("103")
        try:
            with self.assertRaises(ValueError):
                two.command(dict(type="join", campaign="other"))
            one.claim()
            two.claim()
            self.assertEqual((one.lead, two.lead), ("b", "a"))
            self.save("dnc", "102")
            with self.assertRaises(ValueError):
                one.place()
            one.command(dict(type="skip"))
            one.claim()
            self.assertEqual(one.phase, "Waiting")
        finally:
            self.p.phones.clear()

    async def test_progressive_real_call_and_wrap(self):
        self.save("campaign", "help", mode="progressive", wrap=0)
        self.save("lead", "sale", campaign="help", number="102", consent=True)
        await self.b.dial()
        d = self.agent("101")
        try:
            d.tick()
            self.assertEqual(d.phase, "Dialing")
            await self.b.accept()
            for _ in range(30):
                if d.phase == "On call":
                    break
                await asyncio.sleep(0.05)
            self.assertEqual(d.phase, "On call")
            with self.assertRaises(ValueError):
                d.dispose({"id": "sale", "code": "DNC"})
            d.command(dict(type="pause", reason="BREAK"))
            d.phone.leg.remote_end("Ended")
            await self.b.recv("BYE ")
            await asyncio.sleep(0.08)
            self.assertEqual(d.phase, "Disposition")
            with self.assertRaises(ValueError):
                d.command(dict(type="ready"))
            d.dispose(dict(id="sale", code="DNC"))
            d.tick()
            self.assertTrue(self.db.get("main", "dnc", "102"))
            self.assertEqual(d.phase, "Paused")
        finally:
            self.p.phones.clear()

    async def test_agent_page_and_export_filter(self):
        for path in ("/agent.html", "/agent", "/portal", "/portal.js", "/agent.js"):
            self.assertEqual((await self.web.get(path)).status, 200, path)
        await self.login()
        res = await self.web.post(
            "/api/member",
            json=dict(
                name="Audit",
                id="a@example.org",
                password=P,
                numbers=["101"],
                grants=["export"],
            ),
        )
        self.assertEqual(res.status, 200)
        await self.login("a@example.org")
        with self.db.conn:
            for num in ("101", "102"):
                self.db.log(
                    "main",
                    "cdr",
                    dict(
                        id="x" + num,
                        start=0,
                        src=num,
                        dest="103",
                        target="103",
                        direction="internal",
                        seconds=0,
                        state="Busy",
                        reason="Busy",
                        billsec=0,
                        amount=70,
                        recording="test",
                        mailbox="",
                    ),
                )
        out = await (await self.web.get("/api/export")).text()
        self.assertIn("x101", out)
        self.assertNotIn("x102", out)
        self.assertNotIn(",70", out)

    async def test_smtp_settings_and_password_change(self):
        await self.login()
        cfg = dict(
            host="smtp.example.org",
            port=587,
            login="mail",
            sender="relay@example.org",
            security="starttls",
            password="sample-only-not-real",
        )

        async def post(action, x):
            return await self.web.post("/api/" + action, json=x)

        with patch.dict(os.environ, {"RELAY_SMTP_HOST": ""}):
            self.assertEqual((await post("smtp", cfg)).status, 200)
            self.assertEqual(
                (
                    await post("smtp", dict(cfg, host="mail.example.org", password=""))
                ).status,
                400,
            )
            self.assertEqual(
                (await post("smtp", dict(cfg, security="plain"))).status, 400
            )
            data = await (await self.web.get("/api/state")).json()
            self.assertTrue(data["smtp"])
            self.assertNotIn(cfg["password"], str(data))
            self.assertNotIn("_secret", str(data))
            user = dict(
                id="mail@example.org",
                name="Listener",
                password=P,
                otp=True,
                grants=["history"],
            )
            self.assertEqual((await post("member", user)).status, 200)
            with patch("access.smtplib.SMTP") as fake:
                r = await post("login", dict(user=user["id"], password=P))
                client = fake.return_value.__enter__.return_value
                client.starttls.assert_called_once()
                client.login.assert_called_once_with("mail", cfg["password"])
                message = client.send_message.call_args.args[0]
                self.assertEqual(str(message["To"]), user["id"])
                code = re.search(r"\b\d{6}\b", message.get_content()).group()
                self.assertEqual(
                    (await post("login", dict(await r.json(), code=code))).status, 200
                )
            self.assertEqual((await post("smtp", cfg)).status, 403)
            self.assertFalse(
                (await (await self.web.get("/api/state")).json())["delivery"]
            )
            self.assertEqual(
                (
                    await post("password", dict(current="wrong", password=P + "2"))
                ).status,
                400,
            )
            self.assertEqual(
                (await post("password", dict(current=P, password=P + "2"))).status, 200
            )
            self.assertEqual((await self.web.get("/api/state")).status, 401)
            from store import verify

            saved = self.db.get("main", "member", user["id"])["_pw"]
            self.assertFalse(verify(P, saved))
            self.assertTrue(verify(P + "2", saved))

    async def test_rejoin_disposition_and_private_callback(self):
        from datetime import datetime, timezone

        self.save("campaign", "help", wrap=0)
        self.save("lead", "rl", number="102", consent=True, campaign="help")
        try:
            d = self.agent("101")
            d.claim()
            d.place()
            await asyncio.sleep(0.25)
            self.assertEqual(d.phase, "Disposition")
            from dialer import Desk

            d = Desk(self.p, d.phone, d.a)
            self.assertEqual(d.phase, "Disposition")
            with self.assertRaises(ValueError):
                d.dispose({"id": "rl", "code": "CALLBK", "due": "2000-01-01T00:00:00Z"})
            d.dispose(
                {
                    "id": "rl",
                    "code": "CALLBK",
                    "due": "2099-01-01T00:00:00Z",
                    "personal": True,
                }
            )
            d.tick()
            self.assertEqual(d.phase, "Paused")
            d.command(dict(type="ready"))
            d.claim()
            self.assertEqual(d.phase, "Waiting")
            other = self.agent("103")
            with patch(
                "dialer.now",
                return_value=int(datetime(2099, 1, 3, tzinfo=timezone.utc).timestamp()),
            ):
                other.claim()
                self.assertFalse(other.lead)
                d.claim()
                self.assertEqual(d.lead, "rl")
        finally:
            self.p.phones.clear()

    async def test_inbound_group_assignment(self):
        self.save("campaign", "help")
        self.save("queue", "610", members="101,102", timeout=20)
        self.save("queue", "611", members="103", timeout=20)
        try:
            d = self.agent("101")
            with self.assertRaises(ValueError):
                d.command(dict(type="join", groups=["611"]))
            d.command(dict(type="join", groups=["610"]))
            self.assertTrue(d.phone.paused)
            d.command(dict(type="ready"))
            self.assertEqual(self.p.status("main", "101"), "Available")
            d.command(dict(type="pause", reason="LUNCH"))
            self.assertEqual(self.p.status("main", "101"), "Paused")
        finally:
            self.p.phones.clear()

    async def test_inbound_scheduled_forward_closed_branch(self):
        self.carrier()
        self.save(
            "forward", "+12025550100", target="101", when="schedule", closed="103"
        )
        await self.c.dial()
        with patch("switch.window", return_value=False):
            await self.b.dial("INVITE", "+12025550100", trusted=True)
            await self.c.accept()
            await self.b.answered()
            await self.b.hangup()
        self.assertEqual(self.db.logs("main", "cdr")[0]["target"], "103")

    async def test_missing_otp_transport_fails_closed(self):
        from access import save_member, ROOT, Auth

        cfg = dict(id="reader@example.org", name="Reader", password=P, otp=True)
        login = dict(user=cfg["id"], password=P)
        with patch.dict(
            os.environ,
            {
                "RELAY_SMTP_HOST": "smtp.example.org",
                "RELAY_SMTP_FROM": "pbx@example.org",
            },
        ):
            with self.db.conn:
                save_member(self.db, "main", ROOT, cfg)
            with patch("access.send_code", side_effect=OSError("internal detail")):
                res = await self.web.post("/api/login", json=login)
                self.assertEqual(res.status, 400)
                self.assertNotIn("internal detail", await res.text())
            auth = Auth(self.db)
            with patch("access.send_code") as mail:
                _, _, ticket = await auth.login(login, "ip")
                correct = mail.call_args.args[-1]
                for _ in range(5):
                    with self.assertRaises(ValueError):
                        await auth.login(dict(ticket=ticket, code="bad"), "ip")
                with self.assertRaises(ValueError):
                    await auth.login(dict(ticket=ticket, code=correct), "ip")
        with patch.dict(os.environ, {"RELAY_SMTP_HOST": ""}):
            self.assertEqual(
                (await self.web.post("/api/login", json=login)).status, 400
            )
        self.assertEqual((await self.web.get("/api/state")).status, 401)

    def enable_routes(self):
        os.environ.update(RELAY_IP_FORWARD="1", RELAY_FORWARD_NETWORKS="127.0.0.1/32")

    def route_to(self, name, ua, **kw):
        self.save("froute", name, host=HOST, port=ua.sip.getsockname()[1], **kw)

    async def test_ip_forward_priority_failover(self):
        self.enable_routes()
        self.carrier()
        self.route_to("first", self.a)
        self.route_to("second", self.c)
        self.save("fgroup", "fallback", members="first,second", strategy="priority")
        self.save("forward", "+12025550100", target="group:fallback")
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        invite = await self.a.recv("INVITE ")
        h = [(k, invite[k]) for k in ("Via", "From", "Call-ID", "CSeq")]
        h.append(("To", invite["To"] + ";tag=" + token()))
        self.a.sip.sendto(message("SIP/2.0 486 Busy Here", h), self.a.peer)
        await self.a.recv("ACK ")
        await self.c.accept()
        await self.b.answered()
        self.b.send(37)
        self.c.send(48)
        await self.c.hear(37)
        await self.b.hear(48)
        await self.b.hangup()
        row = self.db.logs("main", "cdr")[0]
        self.assertEqual(row["forward_route"], "second")
        self.assertEqual(row["forward_group"], "fallback")
        self.assertEqual(row["route_attempts"], ["first", "second"])

    async def test_ip_to_ip_source_and_prefix(self):
        self.enable_routes()
        self.route_to("dest", self.c)
        self.save("ingress", "peer", host=HOST, port=self.b.sip.getsockname()[1],
                  prefix="+1202", target="route:dest")
        with self.assertRaises(ValueError):
            self.save("ingress", "overlap", host=HOST, port=self.b.sip.getsockname()[1],
                      prefix="+1202555", target="route:dest")
        with self.assertRaises(ValueError):
            self.save("froute", "outside", host="192.0.2.1")
        await self.a.dial("INVITE", "+12025550188", trusted=True)
        await self.a.recv("SIP/2.0 401")
        await self.b.dial("INVITE", "+13015550188", trusted=True)
        await self.b.recv("SIP/2.0 401")
        await self.b.dial("INVITE", "+12025550188", trusted=True)
        await self.c.accept()
        await self.b.answered()
        self.c.send(48)
        await self.b.hear(48)
        await self.b.hangup()
        self.assertEqual(self.db.logs("main", "cdr")[0]["ingress"], "peer")
        os.environ["RELAY_IP_FORWARD"] = "0"
        await self.b.dial("INVITE", "+12025550188", trusted=True)
        await self.b.recv("SIP/2.0 401")

    async def test_route_group_permission_and_bulk(self):
        self.enable_routes()
        self.carrier()
        self.route_to("allowed", self.c)
        self.route_to("denied", self.a)
        self.save("fgroup", "team", members="allowed")
        await self.login()
        acct = dict(id="team@example.org", name="Team", password=P,
                    grants=["forward.create", "forward.write", "history"], numbers=["+12025550100", "101"],
                    route_groups=["team"])
        self.assertEqual((await self.web.post("/api/member", json=acct)).status, 200)
        await self.login(acct["id"])
        state = await (await self.web.get("/api/state")).json()
        self.assertFalse(state["froute"])
        self.assertNotIn("denied", str(state["options"]))
        for target in ("route:denied", "route:allowed"):
            r = await self.web.post("/api/save", json=dict(kind="forward", id="101", target=target))
            self.assertEqual(r.status, 403)
        r = await self.web.post("/api/bulk_forward", json=dict(ids=["101", "+12025550100"], target="group:team"))
        self.assertEqual(r.status, 200, await r.text())
        self.assertEqual(self.db.get("main", "forward", "101")["_owner"], acct["id"])
        r = await self.web.post("/api/bulk_forward", json=dict(ids=["101", "102"], target="group:team"))
        self.assertEqual(r.status, 403)
        await self.login()
        r = await self.web.post("/api/assign_routes", json=dict(users=[acct["id"]], route_groups=[], routes=[]))
        self.assertEqual(r.status, 200, await r.text())
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.b.recv("SIP/2.0 403")

    async def test_longest_idle_queue(self):
        await self.b.dial()
        await asyncio.sleep(.03)
        await self.c.dial()
        self.save("queue", "610", members="103,102", mode="longest-idle")
        await self.a.dial("INVITE", "610")
        await self.a.answered()
        await self.b.accept()
        await self.a.hangup()

    async def test_interpreter_config_and_pipeline(self):
        import aiohttp
        from media import Interpreter
        from types import SimpleNamespace
        from providers import active_profile
        os.environ["RELAY_AI_ALLOW_LOCAL"] = "1"
        received = []
        async def stt(r):
            reader = await r.multipart()
            part = await reader.next()
            self.assertEqual(part.name, "file")
            self.assertEqual(bytes(await part.read())[:4], b"RIFF")
            received.append("stt")
            return web.json_response({"text": "hello"})
        async def chat(r):
            body = await r.json()
            self.assertEqual(body["model"], "translate-test")
            self.assertEqual(body["messages"][-1]["content"], "hello")
            self.assertTrue(r.headers["x-opencode-session"].startswith("ses_"))
            received.append("chat")
            return web.json_response({"choices":[{"message":{"content":"hola"}}]})
        async def tts(r):
            self.assertEqual((await r.json())["input"], "hola")
            received.append("tts")
            return web.Response(body=Interpreter.wav_bytes(BEEP), content_type="audio/wav")
        mock = web.Application()
        mock.router.add_post("/stt", stt)
        mock.router.add_post("/chat", chat)
        mock.router.add_post("/tts", tts)
        async with TestServer(mock) as test:
            url = str(test.make_url("/")).rstrip("/")
            await self.login()
            data = dict(mode="opencode", enabled=True, url=url+"/chat", model="translate-test",
                        api_key="test-secret", stt_url=url+"/stt", stt_model="speech-test",
                        tts_url=url+"/tts", tts_model="voice-test", voice="alloy")
            r = await self.web.post("/api/interpreter", json=data)
            self.assertEqual(r.status, 200, await r.text())
            state = await (await self.web.get("/api/state")).json()
            self.assertNotIn("test-secret", str(state))
            self.assertTrue(state["interpreter"]["has_key"])
            call = SimpleNamespace(id="test", hold=False, a=SimpleNamespace(hold=False), b=SimpleNamespace(hold=False))
            ai = Interpreter(call, ["en", "es"], active_profile(self.db,"main"))
            call.ai = ai
            try:
                async with aiohttp.ClientSession() as client:
                    await ai.translate_turn(client, 0, BEEP)
                self.assertEqual(received, ["stt", "chat", "tts"])
                self.assertEqual(ai.text[0], "hola")
                self.assertTrue(ai.out[0].buf)
            finally:
                ai.close()
                await asyncio.gather(*ai.tasks, return_exceptions=True)
            r = await self.web.post("/api/interpreter", json=dict(data, url="http://example.com/chat"))
            self.assertEqual(r.status, 400)
            await self.login("101")
            r = await self.web.post("/api/interpreter", json=data)
            self.assertEqual(r.status, 403)

    async def test_route_round_robin_and_capacity(self):
        self.enable_routes()
        self.route_to("east", self.b)
        self.route_to("west", self.c)
        self.save("fgroup", "rotate", members="east,west", strategy="round-robin", limit=1)
        self.save("forward", "105", target="group:rotate")
        await self.a.dial("INVITE", "105")
        await self.b.accept()
        await self.a.answered()
        # A second, separately authenticated caller is denied while the group is full.
        other = UA("104", self.p)
        self.save("extension", "104", password=P)
        try:
            await other.dial("INVITE", "105")
            await other.recv("SIP/2.0 503")
            self.assertEqual(self.db.logs("main", "cdr")[0]["reason"], "Capacity")
            await self.a.hangup()
            await self.b.recv("BYE ")
            await self.a.dial("INVITE", "105")
            await self.c.accept()
            await self.a.answered()
            await self.a.hangup()
            self.assertEqual(self.db.logs("main", "cdr")[0]["forward_route"], "west")
            self.assertFalse(self.p.route_calls)
        finally:
            other.close()

    async def test_route_probe_and_rated_credit(self):
        self.enable_routes()
        self.carrier()
        self.route_to("paid", self.c, price=.06, block=60, probe=True)
        self.save("forward", "+12025550100", target="route:paid")
        probe = asyncio.create_task(self.p.sip.probe((HOST, self.c.sip.getsockname()[1])))
        req = await self.c.recv("OPTIONS ")
        h = [(k, req[k]) for k in ("Via", "From", "Call-ID", "CSeq")]
        h.append(("To", req["To"] + ";tag=" + token()))
        self.c.sip.sendto(message("SIP/2.0 200 OK", h), self.c.peer)
        self.assertEqual(await probe, "Up")
        self.p.pstn = True
        os.environ["RELAY_PAID_FORWARD"] = "1"
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.b.recv("SIP/2.0 480")
        self.db.adjust("main", 120000, "Test credit")
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.c.accept()
        await self.b.answered()
        self.assertGreater(self.db.tenants()[0]["held"], 0)
        await self.b.hangup()
        self.assertEqual(self.db.logs("main", "cdr")[0]["amount"], 60000)
        self.assertEqual(self.db.tenants()[0]["held"], 0)

    async def test_interpreter_clear_disabled_credentials(self):
        from providers import configure, profile_view
        with self.db.conn:
            configure(self.db, "main", dict(mode="realtime", api_key="mock-key"))
            configure(self.db, "main", dict(mode="realtime", enabled=False, clear_keys=True))
        self.assertFalse(profile_view(self.db, "main")["has_key"])
        self.assertFalse(profile_view(self.db, "main")["enabled"])

    async def customer_setup(self):
        self.enable_routes()
        self.carrier()
        self.route_to("gateway", self.c, price=0.06)
        await self.login()
        user = "client@example.org"

        async def send(**x):
            r = await self.web.post("/api/customer", json=x)
            self.assertEqual(r.status, 200, await r.text())
            return await r.json()

        r = await self.web.post(
            "/api/member",
            json=dict(
                id=user,
                name="Client",
                password=P,
                grants=["forward", "forward.create", "forward.write"],
            ),
        )
        self.assertEqual(r.status, 200, await r.text())
        await send(op="assign", user=user, numbers=["+12025550100"], routes=["gateway"])
        await send(op="credit", user=user, amount="10", note="Test")
        await self.login(user)
        return user, send

    async def test_customer_routing_and_charge(self):
        user, send = await self.customer_setup()
        self.p.pstn = True
        os.environ["RELAY_PAID_FORWARD"] = "1"
        target = await send(
            op="edit",
            kind="target",
            name="Support",
            destination="108",
            route="route:gateway",
        )
        flow = await send(op="edit", kind="flow", name="English", strategy="least-busy")
        await send(
            op="edit", kind="link", target=target["id"], flow=flow["id"], daily=1
        )
        await send(op="edit", kind="binding", id="+12025550100", flow=flow["id"])
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.c.accept()
        self.assertIn("sip:108@", self.c.local)
        await self.b.answered()
        self.c.send(44)
        await self.b.hear(44)
        await self.b.hangup()
        v = await send(op="view")
        self.assertEqual(v["profile"]["balance"], 9940000)
        self.assertEqual(v["calls"][0]["attempts"], ["Support"])
        self.assertEqual(self.db.tenants()[0]["balance"], 0)
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.b.recv("SIP/2.0 480")
        await send(op="edit", kind="block", caller="102")
        await self.b.dial("INVITE", "+12025550100", trusted=True)
        await self.b.recv("SIP/2.0 480")
        self.assertEqual((await send(op="view"))["calls"][0]["reason"], "Blocked")

    async def test_customer_privileges_and_payment(self):
        import json, hashlib

        user, send = await self.customer_setup()
        for url, x in [
            ("customer", dict(op="credit", amount=500)),
            ("customer", dict(op="edit", kind="binding", id="101")),
            (
                "customer",
                dict(
                    op="edit",
                    kind="target",
                    name="Wrong",
                    route="route:hidden",
                    destination="123",
                ),
            ),
            ("save", dict(kind="forward", id="+12025550100", target="103")),
        ]:
            self.assertEqual((await self.web.post("/api/" + url, json=x)).status, 403)
        self.assertTrue((await (await self.web.get("/api/state")).json())["customer"])
        with self.db.conn:
            self.db.put(
                "main",
                "invoice",
                dict(
                    id="order",
                    wallet="wallet",
                    user=user,
                    status="Pending",
                    amount=5000000,
                ),
            )
        with patch.dict(
            os.environ,
            {
                f"DV_{key}": "test"
                for key in ["BASE", "KEY", "STORE", "SECRET", "PAY_HOST"]
            },
        ):
            event = dict(
                type="PaymentReceived",
                status="completed",
                transactions=dict(
                    blockchain="tron", tx_hash="abc", bc_uniq_key="0", amount_usd="5"
                ),
                amount="5",
                wallet=dict(id="wallet", store_external_id="order"),
            )
            raw = json.dumps(event).encode()

            async def callback(sign):
                return await self.web.post(
                    "/dv-webhook",
                    data=raw,
                    headers={"Content-Type": "application/json", "X-Sign": sign},
                )

            self.assertEqual((await callback("bad")).status, 403)
            for _ in range(2):
                self.assertEqual(
                    (await callback(hashlib.sha256(raw + b"test").hexdigest())).status,
                    200,
                )
            self.assertEqual((await send(op="view"))["profile"]["balance"], 15000000)

    async def test_customer_checkout_and_preset_isolation(self):
        from unittest.mock import AsyncMock, MagicMock
        import customer

        user, send = await self.customer_setup()
        response = MagicMock(status=200)
        response.json = AsyncMock(
            return_value=dict(
                data=dict(
                    store_id="shop",
                    id="wallet",
                    store_external_id="order",
                    pay_url="https://pay.example.org/checkout",
                )
            )
        )
        with (
            patch.dict(
                os.environ,
                dict(
                    DV_BASE="https://gateway.example.org",
                    DV_KEY="test",
                    DV_STORE="shop",
                    DV_PAY_HOST="pay.example.org",
                    DV_SECRET="test",
                ),
            ),
            patch("customer.uuid.uuid4", return_value="order"),
            patch("customer.aiohttp.ClientSession") as client,
        ):
            get = MagicMock()
            client.return_value.__aenter__.return_value.get = get
            get.return_value.__aenter__.return_value = response
            order = await customer.invoice(self.db, "main", user, dict(amount="10.50"))
            self.assertEqual(order["status"], "Pending")
            self.assertEqual(get.call_args.kwargs["params"]["amount"], "10.50")
        target = await send(
            op="edit",
            kind="target",
            name="private",
            destination="123",
            route="route:gateway",
        )
        await self.login()
        second = "second@example.org"
        account = dict(
            id=second,
            name="Other",
            password=P,
            customer=True,
            grants=["forward", "forward.create", "forward.write"],
        )
        r = await self.web.post(
            "/api/member", json=dict(account, numbers=["+12025550100"])
        )
        self.assertEqual(r.status, 400)
        self.assertFalse(self.db.get("main", "member", second))
        r = await self.web.post("/api/member", json=account)
        self.assertEqual(r.status, 200, await r.text())
        await self.login(second)
        view = await send(op="view")
        self.assertFalse(view["target"] or view["invoice"] or view["ledger"])
        self.assertEqual(
            (
                await self.web.post(
                    "/api/customer",
                    json=dict(op="edit", kind="target", id=target["id"]),
                )
            ).status,
            403,
        )

    async def test_forwarding_upgrade_and_assignment_changes(self):
        self.enable_routes()
        self.carrier()
        self.route_to("gateway", self.c)
        await self.login()
        user = "older@example.org"
        account = dict(id=user, name="Older", password=P,
                       grants=["forward.create", "forward.write"])
        result = await self.web.post("/api/member", json=account)
        self.assertEqual(result.status, 200, await result.text())
        await self.login(user)
        self.assertTrue((await (await self.web.get("/api/state")).json())["forwarding_pending"])
        view = await self.web.post("/api/customer", json=dict(op="view"))
        self.assertTrue((await view.json())["profile"]["pending"])
        denied = await self.web.post("/api/customer", json=dict(
            op="edit", kind="binding", id="+12025550100"))
        self.assertEqual(denied.status, 403)
        await self.login()
        result = await self.web.post("/api/customer", json=dict(
            op="assign", user=user, numbers=["+12025550100"], routes=["gateway"]))
        self.assertEqual(result.status, 200, await result.text())
        account.update(edit=True, numbers=[], routes=[], password="")
        result = await self.web.post("/api/member", json=account)
        self.assertEqual(result.status, 200, await result.text())
        self.assertEqual(self.db.get("main", "customer", user)["numbers"], [])
        self.assertEqual(self.db.get("main", "member", user)["routes"], [])
