"""Local state machine. Capabilities die with this broker process."""

import copy
import secrets
import threading
import time
from dataclasses import dataclass, field

from .vault import Peer, Refused, require


@dataclass
class Request:
    rid: str
    peer: Peer
    chat: str
    reason: str = field(repr=False)
    items: list = field(repr=False)
    expires: float
    state: str = "pending"
    selection: tuple = ()


class Approvals:
    def __init__(self, vault, *, ttl=120, clock=time.monotonic):
        self.vault = vault
        self.requests = {}
        self.lock = threading.RLock()
        self.ttl = ttl
        self.clock = clock
        self.paused = False

    def _finish(self, r, state, items=()):
        r.state = state
        r.reason = ""
        r.selection = ()
        with self.vault.atomic():
            self.vault.audit(r, state, items)

    def tick(self):
        with self.lock:
            now = self.clock()
            for rid, r in list(self.requests.items()):
                if now >= r.expires and r.state in ("pending", "approved"):
                    self._finish(r, "expired")
                if now >= r.expires + 300:
                    del self.requests[rid]

    def pause(self, paused):
        with self.lock:
            require(type(paused) is bool)
            self.paused = paused
            if paused:
                for r in self.requests.values():
                    if r.state in ("pending", "approved"):
                        self._finish(r, "denied")

    def request(self, peer, library, chat, reason, **filters):
        with self.lock:
            self.tick()
            require(not self.paused and library == self.vault.library)
            require(
                len(self.requests) < 1024
                and sum(r.state == "pending" for r in self.requests.values()) < 16
            )
            require(
                type(reason) is str
                and 1 <= len(reason) <= 180
                and reason.isprintable()
                and reason.strip()
            )
            require(
                set(filters)
                <= {"after", "until", "start", "end", "kinds", "numbers", "occurrences"}
            )
            for key in ("kinds", "numbers", "occurrences"):
                if key in filters:
                    require(type(filters[key]) is list and filters[key])
            items = self.vault.scope(chat, **filters)
            require(0 < len(items) <= 200)
            for key, column in [
                ("occurrences", "occurrence"),
                ("numbers", "number"),
                ("kinds", "kind"),
            ]:
                if key in filters:
                    require(set(filters[key]) == {row[column] for row in items})
            rid = secrets.token_hex(24)
            req = Request(rid, peer, chat, reason, items, self.clock() + self.ttl)
            with self.vault.atomic():
                self.vault.audit(req, "pending", items)
            self.requests[rid] = req
            return {"request_id": rid, "state": "pending", "count": len(items)}

    def pending(self):
        with self.lock:
            self.tick()
            return [
                dict(
                    request_id=r.rid,
                    agent=r.peer.agent,
                    destination=r.peer.destination,
                    chat=r.chat,
                    reason=r.reason,
                    items=copy.deepcopy(r.items),
                    expires_in=max(0, int(r.expires - self.clock())),
                )
                for r in self.requests.values()
                if r.state == "pending"
            ]

    def decide(self, rid, selection, authenticate):
        with self.lock:
            self.tick()
            req = self.requests.get(rid)
            require(req and req.state == "pending" and type(selection) is list)
            require(
                all(type(i) is int for i in selection) and len(set(selection)) == len(selection)
            )
            chosen = tuple(i["occurrence"] for i in req.items if i["occurrence"] in selection)
            require(len(chosen) == len(selection))
            if not chosen:
                self._finish(req, "denied")
                return "denied"
        # Never hold a database lock while a person authenticates.
        try:
            authorized = authenticate() is True
        except Exception:
            authorized = False
        with self.lock:
            self.tick()
            require(req.state == "pending" and not self.paused)
            if not authorized:
                self._finish(req, "denied")
                return "denied"
            selected = [item for item in req.items if item["occurrence"] in chosen]
            with self.vault.atomic():
                self.vault.audit(req, "approved", selected)
            req.selection = chosen
            req.reason = ""
            req.state = "approved"
            return req.state

    def status(self, peer, request_id, collect=False):
        with self.lock:
            self.tick()
            r = self.requests.get(request_id)
            require(r and r.peer == peer and type(collect) is bool)
            if not collect or r.state != "approved":
                return {"state": r.state}
            require(not self.paused and r.selection)
            selected = [i for i in r.items if i["occurrence"] in r.selection]
            require(len(selected) == len(r.selection))
            # Burn the grant before reading. No retry on corruption, audit failure or lost reply.
            r.state = "failed"
            r.selection = ()
            try:
                with self.vault.atomic():
                    require(self.clock() < r.expires)
                    values = self.vault._release(r.chat, selected)
                    require(self.clock() < r.expires)
                    self.vault.audit(r, "released", selected)
            except Exception:
                self._finish(r, "failed")
                raise Refused() from None
            r.state = "released"
            return {"state": r.state, "fields": values}
