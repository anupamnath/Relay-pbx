"""20 ms media frames. Internal format is 8 kHz mono PCM16 LE."""

import asyncio, audioop, base64, ctypes as c, math, os, struct, time, wave
from fractions import Fraction
from pathlib import Path
import aiohttp
import av
from aiortc import (
    RTCPeerConnection,
    RTCConfiguration,
    RTCIceServer,
    RTCSessionDescription,
    MediaStreamTrack,
)
from aiortc.mediastreams import MediaStreamError

lib = c.CDLL(str(Path(__file__).resolve().parent / "native/librelay.so"))
assert lib.relay_abi() == 1
lib.relay_rtp.argtypes = [c.c_char_p, c.c_size_t]
lib.relay_rtp.restype = c.c_uint32
lib.relay_newer.argtypes = [c.c_uint16] * 2
lib.relay_cost.argtypes = [c.c_uint32] * 3
lib.relay_cost.restype = c.c_uint64
lib.relay_mix.argtypes = [c.c_char_p, c.c_size_t] * 2 + [c.c_void_p, c.c_size_t]
cost = lib.relay_cost
SILENCE = bytes(320)


def mix(*frames):
    result = SILENCE
    for f in frames:
        if not f or f == SILENCE:
            continue
        if result == SILENCE:
            result = f
            continue
        dest = c.create_string_buffer(320)
        if lib.relay_mix(result, len(result), f, len(f), dest, 320) != 320:
            raise ValueError("Frame size mismatch")
        result = dest.raw
    return result


def tone(hz=440):
    return struct.pack(
        "<160h",
        *[int(4200 * math.sin(2 * math.pi * hz * j / 8000)) for j in range(160)],
    )


RING = mix(tone(450), tone(500))
BEEP = tone(900)


def writer(path):
    f = wave.open(str(path), "wb")
    f.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
    return f


def prompt(data):
    with wave.open(data, "rb") as w:
        rate = w.getframerate()
        n = w.getnchannels()
        if (
            w.getsampwidth() != 2
            or n not in [1, 2]
            or rate not in range(8000, 96001)
            or not 0 < w.getnframes() <= rate * 60
        ):
            raise ValueError("Use a 16-bit PCM WAV, mono or stereo, up to 60 seconds")
        body = w.readframes(w.getnframes())
        if n == 2:
            body = audioop.tomono(body, 2, 0.5, 0.5)
        return audioop.ratecv(body, 2, 1, rate, 8000, None)[0]


class Frames:
    def __init__(self, seconds=0.32):
        self.buf = bytearray()
        self.max = int(seconds * 50) * 320

    def add(self, data):
        self.buf.extend(data)
        if len(self.buf) > self.max:
            del self.buf[: len(self.buf) - self.max]

    def pop(self):
        if len(self.buf) < 320:
            return SILENCE
        data = bytes(self.buf[:320])
        del self.buf[:320]
        return data

    def clear(self):
        self.buf.clear()


class Leg:
    def __init__(self, who):
        self.who = who
        self.call = None
        self.audio = Frames()
        self.ready = asyncio.Event()
        self.accepted = self.closed = self.mute = self.hold = False
        self.reason = "No answer"

    def take(self):
        return SILENCE if self.mute or self.hold else self.audio.pop()

    def answer(self):
        self.accepted = True
        self.ready.set()

    def remote_end(self, reason="Ended"):
        if self.closed:
            return
        self.closed = True
        self.reason = reason
        self.ready.set()
        if self.call:
            self.call.left(self)

    def close(self, reason):
        self.closed = True
        self.ready.set()


class Downlink(MediaStreamTrack):
    kind = "audio"

    def __init__(self):
        super().__init__()
        self.queue = Frames()
        self.epoch = None
        self.idx = 0

    async def recv(self):
        if self.readyState != "live":
            raise MediaStreamError
        tm = time.monotonic()
        if self.epoch is None or tm - self.epoch - self.idx / 8000 > 0.2:
            self.epoch = tm - self.idx / 8000
        await asyncio.sleep(max(0, self.epoch + self.idx / 8000 - tm))
        frame = av.AudioFrame(format="s16", layout="mono", samples=160)
        frame.planes[0].update(self.queue.pop())
        frame.sample_rate = 8000
        frame.time_base = Fraction(1, 8000)
        frame.pts = self.idx
        self.idx += 160
        return frame


class Phone:
    def __init__(self, ws, t, ext):
        self.ws, self.t, self.ext = ws, t, ext
        self.leg = None
        self.paused = self.ready = False
        self.track = Downlink()
        servers = (
            [RTCIceServer(urls=os.environ["RELAY_STUN"])]
            if os.getenv("RELAY_STUN")
            else []
        )
        self.pc = RTCPeerConnection(RTCConfiguration(iceServers=servers))
        self.pc.addTrack(self.track)

        @self.pc.on("track")
        async def on_track(track):
            if track.kind != "audio":
                return
            res = av.AudioResampler(format="s16", layout="mono", rate=8000)
            try:
                while True:
                    frame = await track.recv()
                    for f in res.resample(frame):
                        if (
                            self.leg
                            and self.leg.accepted
                            and not self.leg.mute
                            and not self.leg.hold
                        ):
                            self.leg.audio.add(bytes(f.planes[0])[: f.samples * 2])
            except MediaStreamError:
                pass

        @self.pc.on("connectionstatechange")
        async def state():
            self.ready = self.pc.connectionState == "connected"
            if self.pc.connectionState in ("failed", "closed"):
                await self.ws.close()

    async def offer(self, sdp):
        await self.pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="offer"))
        await self.pc.setLocalDescription(await self.pc.createAnswer())
        await self.ws.send_json(dict(type="answer", sdp=self.pc.localDescription.sdp))

    def notify(self, kind, **data):
        async def send():
            try:
                await self.ws.send_json(dict(type=kind, **data))
            except (ConnectionError, RuntimeError):
                pass

        asyncio.create_task(send())


class WebLeg(Leg):
    def __init__(self, phone):
        super().__init__(phone.ext)
        self.phone = phone
        phone.leg = self
        phone.track.queue.clear()

    def ring(self, caller):
        self.phone.desk.change("Ringing")
        self.phone.notify("incoming", number=caller, id=self.call.id)

    def answer(self):
        super().answer()
        self.phone.desk.change("On call", self.phone.desk.reason)
        self.phone.notify("connected", id=self.call.id)

    def send(self, pcm):
        if not self.closed:
            self.phone.track.queue.add(pcm)

    def close(self, reason):
        super().close(reason)
        if self.phone.leg is self:
            self.phone.leg = None
            self.phone.track.queue.clear()
            self.phone.notify("ended", reason=reason)
            self.phone.desk.ended(self, reason)


class Interpreter:
    """Two independent streaming sessions. Do not feed the generated speech back to the model."""

    def __init__(self, call, languages):
        self.call = call
        self.lang = languages
        self.out = [Frames(6), Frames(6)]
        self.queues = [asyncio.Queue(50) for _ in range(2)]
        self.text = ["", ""]
        self.ready = [False, False]
        self.tasks = [asyncio.create_task(self.stream(i)) for i in (0, 1)]

    def close(self):
        for task in self.tasks:
            if task != asyncio.current_task():
                task.cancel()

    def feed(self, i, pcm):
        q = self.queues[i]
        if q.full():
            q.get_nowait()
        q.put_nowait(pcm)
        return self.out[i].pop()

    async def uplink(self, ws, i):
        state = None
        while True:
            chunk = bytearray()
            for _ in range(5):
                chunk.extend(await self.queues[i].get())
            high, state = audioop.ratecv(bytes(chunk), 2, 1, 8000, 24000, state)
            await ws.send_json(
                dict(
                    type="session.input_audio_buffer.append",
                    audio=base64.b64encode(high).decode(),
                )
            )

    async def stream(self, i):
        task = None
        ws = None
        try:
            async with aiohttp.ClientSession() as client:
                url = os.getenv(
                    "RELAY_TRANSLATE_URL",
                    "wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate",
                )
                async with asyncio.timeout(10):
                    ws = await client.ws_connect(
                        url,
                        headers={
                            "Authorization": "Bearer "
                            + os.environ["RELAY_TRANSLATE_KEY"]
                        },
                        heartbeat=15,
                    )
                    await ws.send_json(
                        {
                            "type": "session.update",
                            "session": {
                                "audio": {"output": {"language": self.lang[1 - i]}}
                            },
                        }
                    )
                    while True:
                        event = await ws.receive_json()
                        if event["type"] == "error":
                            raise ValueError("Translation setup rejected")
                        if event["type"] == "session.updated":
                            break
                self.ready[i] = True
                task = asyncio.create_task(self.uplink(ws, i))
                state = None
                async for msg in ws:
                    if task.done():
                        await task
                    event = msg.json()
                    kind = event["type"]
                    if kind == "error":
                        raise ValueError("Translation session failed")
                    if (
                        self.call.hold
                        or self.call.a.hold
                        or not self.call.b
                        or self.call.b.hold
                    ):
                        continue
                    if kind == "session.output_audio.delta":
                        pcm, state = audioop.ratecv(
                            base64.b64decode(event["delta"]), 2, 1, 24000, 8000, state
                        )
                        self.out[i].add(pcm)
                    elif kind == "session.output_transcript.delta":
                        self.text[i] = (self.text[i] + event["delta"])[-500:]
                        dest = [self.call.b, self.call.a][i]
                        if isinstance(dest, WebLeg):
                            dest.phone.notify("caption", text=self.text[i])
            raise RuntimeError("Translation disconnected")
        except asyncio.CancelledError:
            raise
        except Exception:
            if self.call.ai is self:
                self.call.disable_ai("Translation stopped • direct audio restored")
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            if ws is not None:
                await ws.close()
