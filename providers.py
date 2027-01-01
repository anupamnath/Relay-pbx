"""Workspace interpreter profiles; secrets are server-side and never returned by the panel.

Realtime is the existing OpenAI translation WebSocket protocol. Pipeline profiles
perform text-only translation between independently configured speech endpoints.
"""
import os, re, ipaddress
from urllib.parse import urlsplit
from store import require, public

MODES = ("realtime", "openai", "anthropic", "opencode")
DEFAULT_REALTIME = "wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate"


def endpoint(value, realtime=False):
    require(isinstance(value, str) and len(value) <= 1000, "Check provider URL")
    u = urlsplit(value)
    allowed = ("wss",) if realtime else ("https",)
    require(u.hostname and not u.username and not u.password and not u.fragment, "Use a complete provider endpoint without URL credentials")
    local = u.hostname == "localhost"
    try:
        ip = ipaddress.ip_address(u.hostname)
    except ValueError:
        pass
    else:
        local = ip.is_loopback
        require(ip.is_global or local, "Private IP provider URLs are not allowed; use loopback or HTTPS DNS names")
    require(u.scheme in allowed or (local and os.getenv("RELAY_AI_ALLOW_LOCAL") == "1" and u.scheme == ("ws" if realtime else "http")),
            "Use HTTPS/WSS, or explicitly enable local loopback providers")
    if local:
        require(os.getenv("RELAY_AI_ALLOW_LOCAL") == "1", "Enable local AI endpoints explicitly")
    hosts = [h.strip().lower() for h in os.getenv("RELAY_AI_HOSTS", "").split(",") if h.strip()]
    require(not hosts or u.hostname.lower() in hosts, "Provider host is not allowlisted")
    return value


def active_profile(db, t):
    row = db.get(t, "interpreter", "active")
    if row is not None:
        return row if row["enabled"] else None
    if os.getenv("RELAY_TRANSLATE_KEY"):
        return dict(id="active", enabled=True, mode="realtime", url=os.getenv("RELAY_TRANSLATE_URL", DEFAULT_REALTIME),
                    _key=os.environ["RELAY_TRANSLATE_KEY"], managed=True)
    return None


def profile_view(db, t):
    row = db.get(t, "interpreter", "active") or active_profile(db, t) or {}
    return {**public(row), "has_key": bool(row.get("_key")), "has_stt_key": bool(row.get("_stt_key")),
            "has_tts_key": bool(row.get("_tts_key"))}


def configure(db, t, x):
    old = db.get(t, "interpreter", "active") or {}
    mode = x.get("mode", "realtime")
    require(mode in MODES, "Unknown interpreter protocol")
    is_enabled = x.get("enabled", True) is True
    if not is_enabled:
        row = dict(old, id="active", mode=mode, enabled=False)
        if x.get("clear_keys") is True or old.get("mode") != mode:
            row.update(_key="", _stt_key="", _tts_key="")
        db.put(t, "interpreter", row)
        return
    row = dict(id="active", enabled=True, mode=mode)
    def field(name, size=180, default=""):
        val = x.get(name, default)
        require(isinstance(val, str) and 0 < len(val.strip()) <= size and val.isprintable(), "Check " + name)
        return val.strip()
    row["url"] = endpoint(field("url", 1000, DEFAULT_REALTIME if mode == "realtime" else ""), mode == "realtime")
    if mode != "realtime":
        for k in ("model", "stt_model", "tts_model", "voice"):
            row[k] = field(k)
        row["stt_url"] = endpoint(field("stt_url", 1000))
        row["tts_url"] = endpoint(field("tts_url", 1000))
    # Blank keeps the key only for the unchanged endpoint and protocol; never
    # accidentally send a previous provider's credential to a newly entered host.
    for name, dest in (("api_key", "url"), ("stt_key", "stt_url"), ("tts_key", "tts_url")):
        attr = "_key" if name == "api_key" else "_" + name
        val = x.get(name, "")
        require(isinstance(val, str) and len(val) <= 4096 and (not val or val.isprintable()), "Invalid API credential")
        unchanged = old.get("mode") == mode and old.get(dest) == row.get(dest)
        row[attr] = val or (old.get(attr, "") if unchanged else "")
        if x.get("clear_keys") is True and not val:
            row[attr] = ""
    require(mode != "realtime" or row["_key"], "Set the realtime API key")
    db.put(t, "interpreter", row)
