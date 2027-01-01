"""Forwarding targets and trust policy shared by the store, API and switch."""
import ipaddress, os, re

KEY = r"[a-zA-Z0-9_-]{1,40}"
ROUTE_TARGET = re.compile(r"(route|group):(" + KEY + r")\Z")
PREFIX = re.compile(r"\+?[0-9]{2,16}\Z")


def split_target(value):
    match = ROUTE_TARGET.fullmatch(value or "")
    if not match:
        return None
    return ("froute" if match[1] == "route" else "fgroup", match[2])


def permitted_ip(host):
    """Fail closed; only explicit service-owner CIDRs allow signaling."""
    try:
        ip = ipaddress.IPv4Address(host)
        if ip.is_unspecified or ip.is_multicast or ip.is_link_local or ip == ipaddress.IPv4Address("255.255.255.255"):
            return False
        return any(ip in ipaddress.IPv4Network(v.strip(), strict=False)
                   for v in os.getenv("RELAY_FORWARD_NETWORKS", "").split(",") if v.strip())
    except (ValueError, TypeError):
        return False


def enabled():
    return os.getenv("RELAY_IP_FORWARD") == "1"


def available_ingress(db, addr, dest):
    """An exact source tuple and numeric prefix; explicit DID mappings take precedence."""
    if not enabled() or not permitted_ip(addr[0]):
        return None
    candidates = []
    for tenant in db.tenants():
        t = tenant["id"]
        if db.get(t, "did", dest):
            return None
        for rule in db.rows(t, "ingress"):
            if (rule["enabled"] and (rule["host"], rule["port"]) == addr
                    and dest.startswith(rule["prefix"])):
                candidates.append((len(rule["prefix"]), t, rule))
    if not candidates:
        return None
    candidates.sort(key=lambda v: -v[0])
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        return None
    _, t, rule = candidates[0]
    return t, rule
