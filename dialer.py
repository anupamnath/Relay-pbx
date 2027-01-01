"""A line-bound agent session. All claim and originate operations run without yielding."""

from store import now, require, public, window, due_time
from access import allows, scoped
from media import WebLeg
import re
from store import DIAL

OUTCOMES = {
    "SALE": "Sale",
    "DEC": "Not interested",
    "A": "Answering machine",
    "DNC": "Do not call",
    "B": "Busy",
    "NA": "No answer",
    "DC": "Wrong number",
    "CALLBK": "Callback",
    "COMP": "Closed",
    "CONTACT": "Connected",
}
PAUSE = {"LOGIN", "BREAK", "LUNCH", "TRAIN", "ADMIN", "OTHER"}


def reserved(p, t, lead, exclude=None):
    if not lead:
        return False
    return any(
        phone is not exclude
        and phone.t == t
        and hasattr(phone, "desk")
        and phone.desk.lead == lead
        for phone in p.phones.values()
    ) or any(c.lead == lead and c.t == t for c in p.calls.values())


def groups_for(db, t, a, ext):
    return [
        dict(id=g["id"], name=g["name"])
        for g in db.rows(t, "queue")
        if g["enabled"]
        and scoped(a, "queue", g["id"])
        and ext in g["members"].split(",")
    ]


class Desk:
    def __init__(self, p, phone, a):
        self.p, self.db, self.phone, self.a, self.t = p, p.db, phone, a, phone.t
        self.user = a["id"]
        self.owner = self.user if self.user != "admin" else "admin:" + phone.ext
        self.groups = []
        self.campaign = self.lead = ""
        self.phase = "Paused"
        self.reason = "LOGIN"
        self.autorun = False
        self.until = self.completed = 0
        self.skips = {}
        phone.paused = True
        phone.external = allows(a, "external")
        phone.desk = self
        rest = self.get("cooldown", self.owner)
        if rest and rest["until"] > now():
            self.until = rest["until"]
            self.phase = "Wrap-up"
        if allows(a, "dialer"):
            for item in self.db.rows(self.t, "lead"):
                if (
                    item.get("_wrap") == self.owner
                    and scoped(a, "campaign", item["campaign"])
                    and not reserved(p, self.t, item["id"], phone)
                ):
                    self.lead = item["id"]
                    self.campaign = item["campaign"]
                    self.phase = "Disposition"
                    break

    def get(self, k, i):
        return self.db.get(self.t, k, i) if i else None

    def report(self):
        item = self.get("lead", self.lead)
        self.phone.notify(
            "desk",
            phase=self.phase,
            reason=self.reason,
            groups=self.groups,
            campaign=self.campaign,
            lead=public(item) if item else None,
            until=self.until,
            completed=self.completed,
            auto=self.autorun,
        )

    def event(self, name, **kw):
        with self.db.conn:
            self.db.log(
                self.t,
                "agent",
                dict(
                    event=name,
                    actor=self.user,
                    line=self.phone.ext,
                    campaign=self.campaign,
                    id=self.lead,
                    **kw,
                ),
            )

    def change(self, phase, reason=""):
        self.phase, self.reason = phase, reason
        self.phone.paused = phase not in ("Ready", "Waiting")
        self.p.mark_idle(self.t, self.phone.ext)
        self.report()

    def eligible(self, row, campaign):
        if not (
            row
            and campaign
            and campaign["enabled"]
            and row["enabled"]
            and row["consent"]
            and campaign["id"] == row["campaign"] == self.campaign
            and scoped(self.a, "campaign", self.campaign)
            and window(campaign)
            and not self.get("dnc", row["number"])
            and (not row["number"].startswith("+") or self.phone.external)
            and not reserved(self.p, self.t, row["id"], self.phone)
        ):
            return False
        if any(
            c.t == self.t and c.dest == row["number"] for c in self.p.calls.values()
        ):
            return False
        for f in self.p.phones.values():
            if (
                f.t == self.t
                and f is not self.phone
                and hasattr(f, "desk")
                and f.desk.lead
                and (self.get("lead", f.desk.lead) or {}).get("number") == row["number"]
            ):
                return False
        if row.get("owner") and row["owner"] != self.owner:
            return False
        if due_time(row.get("due", "")) > now():
            return False
        return row["status"] in ("New", "Callback") or (
            row["status"] in ("No answer", "Busy")
            and bool(row.get("due"))
            and row.get("tries", 0) < campaign.get("attempts", 3)
        )

    def claim(self, selected=""):
        c = self.get("campaign", self.campaign)
        require(
            self.phase in ("Ready", "Waiting")
            and not self.phone.leg
            and self.phone.ready,
            "Set the line to ready first",
        )
        require(
            c
            and c["enabled"]
            and c.get("mode") != "inbound"
            and allows(self.a, "dialer"),
            "Choose an active outbound campaign",
        )
        require(window(c), "Outside campaign calling hours")
        rows = [
            r
            for r in self.db.rows(self.t, "lead")
            if (not selected or r["id"] == selected)
            and self.skips.get(r["id"], 0) <= now()
            and self.eligible(r, c)
        ]
        if not rows:
            self.change("Waiting", "No eligible contacts")
            return
        item = min(
            rows,
            key=lambda r: (
                r["status"] != "Callback",
                due_time(r.get("due", "")),
                r["id"],
            ),
        )
        self.lead = item["id"]
        self.until = now() + 120
        self.change("Preview")
        if c.get("mode") in ("progressive", "manual"):
            self.place()

    def place(self, number=""):
        phone = self.phone
        require(
            phone.ready and not phone.leg and (self.t, phone.ext) not in self.p.lines,
            "Line busy or offline",
        )
        if self.lead:
            require(
                self.phase == "Preview" and self.until > now(),
                "Request a fresh contact",
            )
            row = self.get("lead", self.lead)
            require(
                self.eligible(row, self.get("campaign", self.campaign)),
                "Contact is no longer eligible",
            )
            number = row["number"]
            row.update(
                status="Wrap-up",
                _wrap=self.owner,
                tries=row.get("tries", 0) + 1,
                due="",
            )
            with self.db.conn:
                self.db.put(self.t, "lead", row)
        else:
            require(
                self.phase in ("Ready", "Waiting")
                and not self.autorun
                and allows(self.a, "manual"),
                "Manual dialing needs a ready line and permission",
            )
            require(
                re.fullmatch(DIAL, number)
                and not self.get("dnc", number)
                and (not number.startswith("+") or phone.external),
                "Invalid or restricted number",
            )
        self.until = 0
        call = self.p.start(self.t, WebLeg(phone), number, lead=self.lead)
        self.change("Dialing")
        self.event("DIAL", call=call.id)
        phone.notify("outgoing", id=call.id, number=number)

    def ended(self, leg, reason):
        if leg.call.lead and self.lead and leg is leg.call.a:
            self.change("Disposition", self.reason if self.reason in PAUSE else reason)
        elif self.phase in ("Ready", "Waiting", "Dialing", "On call", "Ringing"):
            self.change(
                "Paused" if self.reason in PAUSE else "Ready",
                self.reason if self.reason in PAUSE else "",
            )

    def dispose(self, x):
        require(
            self.phase == "Disposition" and self.lead and not self.phone.leg,
            "Finish the current call first",
        )
        item = self.get("lead", self.lead)
        require(
            item and item.get("_wrap") == self.owner and x.get("id") == self.lead,
            "Contact is not assigned to this session",
        )
        code = x.get("code")
        require(code in OUTCOMES, "Select an outcome")
        c = self.get("campaign", self.campaign)
        due = owner = ""
        if code == "CALLBK":
            due = x.get("due", "")
            require(due_time(due) > now(), "Select a future callback time")
            owner = self.owner if x.get("personal") is True else ""
        elif (
            code in ("B", "NA")
            and c.get("retry")
            and item["tries"] < c.get("attempts", 3)
        ):
            from datetime import datetime, timezone

            due = datetime.fromtimestamp(
                now() + c["retry"] * 60, timezone.utc
            ).isoformat()
        with self.db.conn:
            self.db.save(
                self.t,
                "lead",
                dict(
                    item,
                    status=OUTCOMES[code],
                    notes=x.get("notes", ""),
                    owner=owner,
                    due=due,
                ),
                True,
            )
            self.db.log(
                self.t,
                "agent",
                dict(
                    event=code,
                    actor=self.user,
                    line=self.phone.ext,
                    campaign=self.campaign,
                    id=self.lead,
                ),
            )
        self.completed += 1
        self.lead = ""
        self.until = now() + c.get("wrap", 10)
        with self.db.conn:
            self.db.put(self.t, "cooldown", dict(id=self.owner, until=self.until))
        self.change("Wrap-up", self.reason if self.reason in PAUSE else "")

    def command(self, x):
        op = x["type"]
        if op == "sync":
            self.report()
        elif op == "join":
            require(
                not self.phone.leg
                and not self.lead
                and self.phase in ("Paused", "Waiting", "Ready"),
                "Complete this contact first",
            )
            cid = x.get("campaign", "")
            c = self.get("campaign", cid)
            require(
                not cid
                or allows(self.a, "dialer")
                and scoped(self.a, "campaign", cid)
                and c
                and c["enabled"],
                "Campaign unavailable",
            )
            groups = x.get("groups", [])
            require(
                isinstance(groups, list)
                and set(groups)
                <= {
                    g["id"] for g in groups_for(self.db, self.t, self.a, self.phone.ext)
                },
                "Invalid inbound group",
            )
            self.groups = groups
            self.campaign = cid
            self.autorun = False
            self.change("Paused", "LOGIN")
            self.event("JOIN", groups=groups)
        elif op == "ready":
            require(
                self.phase in ("Paused", "Ready", "Waiting")
                and not self.phone.leg
                and self.phone.ready,
                "Connect audio or finish this contact first",
            )
            c = self.get("campaign", self.campaign)
            self.autorun = bool(
                c and c.get("mode") == "progressive" and x.get("auto") is True
            )
            self.change("Ready")
            self.event("READY")
        elif op == "pause":
            reason = x.get("reason", "BREAK")
            require(reason in PAUSE, "Invalid pause code")
            self.autorun = False
            if self.phase == "Preview":
                self.lead = ""
            self.change(
                self.phase
                if self.phone.leg or self.phase in ("Wrap-up", "Disposition")
                else "Paused",
                reason,
            )
            self.event("PAUSE", reason=reason)
        elif op == "next":
            self.claim(x.get("id", ""))
        elif op == "skip":
            require(self.phase == "Preview", "No preview")
            self.skips[self.lead] = now() + 60
            self.lead = ""
            self.until = 0
            self.change("Ready")
        elif op == "call":
            self.place(x.get("number", ""))
        elif op == "dispose":
            self.dispose(x)
        else:
            raise ValueError("Unknown agent command")

    def tick(self):
        if not self.phone.ready or self.phone.leg:
            return
        if self.phase == "Preview" and self.until <= now():
            self.lead = ""
            self.change("Paused", "Preview expired")
        if self.phase == "Wrap-up" and self.until <= now():
            self.until = 0
            self.change("Paused" if self.reason else "Ready", self.reason)
        if self.autorun and self.phase in ("Ready", "Waiting"):
            try:
                require(
                    (self.get("campaign", self.campaign) or {}).get("mode")
                    == "progressive",
                    "Campaign mode changed",
                )
                self.claim()
            except ValueError as e:
                self.lead = ""
                self.autorun = False
                self.change("Paused", str(e))
