"""Private SQLite owner. All external references except time are opaque or generated."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .detection import KINDS
from .recognition import recognize
from .spans import validate_spans


class Refused(Exception):
    """A deliberately non-descriptive failure at the trust boundary."""


def require(condition):
    if not condition:
        raise Refused()


def pack(*items):
    return json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode()


@dataclass(frozen=True, repr=False)
class Message:
    chat: str
    source_id: str
    at: int
    text: str
    # Supplied only by a trusted local identity resolver for exact name spans.
    identities: dict[tuple[int, int], str] = field(default_factory=dict)


@dataclass(frozen=True)
class Peer:
    agent: str
    destination: str
    session: str


SCHEMA = """
CREATE TABLE metadata(library TEXT PRIMARY KEY, verifier BLOB NOT NULL);
CREATE TABLE fields(
 id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
 lookup BLOB NOT NULL UNIQUE, nonce BLOB NOT NULL UNIQUE, sealed BLOB);
CREATE TABLE messages(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT NOT NULL,
 origin BLOB UNIQUE NOT NULL, fingerprint BLOB NOT NULL, at INTEGER NOT NULL, body TEXT NOT NULL);
CREATE INDEX by_chat ON messages(chat,seq);
CREATE TABLE occurrence(
 id INTEGER PRIMARY KEY AUTOINCREMENT, seq INTEGER NOT NULL REFERENCES messages,
 slot INTEGER NOT NULL, field INTEGER NOT NULL REFERENCES fields, UNIQUE(seq,slot));
CREATE TABLE audit(
 seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, request TEXT NOT NULL, agent TEXT NOT NULL,
 destination TEXT NOT NULL, session TEXT NOT NULL, chat TEXT NOT NULL,
 outcome TEXT NOT NULL, scope TEXT NOT NULL);
"""


class Vault:
    """Single broker per private database. Never give a database handle to MCP."""

    def __init__(self, home, master, *, create=False):
        require(type(master) is bytes and len(master) == 32)
        root = Path(home).absolute()
        path = root / "vault.sqlite3"
        if os.name == "nt":
            from .win_identity import check_private

            new = create and not root.exists()
            if new:
                root.mkdir(mode=0o700)
            check_private(root, initialize=new)
            if create:
                with path.open("xb"):
                    pass
            check_private(path, initialize=create)
        else:
            if create:
                root.mkdir(mode=0o700, parents=True, exist_ok=True)
            require(
                not root.is_symlink()
                and root.stat().st_uid == os.getuid()
                and root.stat().st_mode & 0o077 == 0
            )
            path = root / "vault.sqlite3"
            if create:
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            require(not path.is_symlink() and path.is_file() and path.stat().st_mode & 0o077 == 0)
        self.lock = threading.RLock()
        self.writer = threading.Lock()
        self.db = sqlite3.connect(
            path.as_uri() + "?mode=rw", uri=True, isolation_level=None, check_same_thread=False
        )
        try:
            self.db.row_factory = sqlite3.Row
            self.db.executescript(
                "PRAGMA foreign_keys=ON; PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY; PRAGMA synchronous=FULL;"
            )
            if create:
                self.db.executescript(SCHEMA)
                self.library = secrets.token_hex(16)
            else:
                self.library = self.db.execute("SELECT library FROM metadata").fetchone()[0]
            keys = HKDF(
                algorithm=hashes.SHA256(),
                length=64,
                salt=bytes.fromhex(self.library),
                info=b"chatveil/v1",
            ).derive(master)
            self.aead = AESGCM(keys[:32])
            self.index_key = keys[32:]
            check = self.tag("verifier")
            if create:
                self.db.execute("INSERT INTO metadata VALUES (?,?)", (self.library, check))
            else:
                require(
                    hmac.compare_digest(
                        check, self.db.execute("SELECT verifier FROM metadata").fetchone()[0]
                    )
                )
        except BaseException:
            self.db.close()
            raise

    def tag(self, *data):
        return hmac.digest(self.index_key, pack(self.library, *data), hashlib.sha256)

    @contextmanager
    def atomic(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def close(self):
        with self.lock:
            self.db.close()

    def _field(self, kind, raw, ref):
        tag = self.tag("field", kind, ref, raw)
        found = self.db.execute("SELECT id FROM fields WHERE lookup=?", (tag,)).fetchone()
        if found:
            return found[0]
        nonce = secrets.token_bytes(12)
        number = self.db.execute(
            "INSERT INTO fields(kind,lookup,nonce) VALUES(?,?,?)", (kind, tag, nonce)
        ).lastrowid
        aad = pack(self.library, number, kind, tag.hex())
        ct = self.aead.encrypt(nonce, raw.encode(), aad)
        self.db.execute("UPDATE fields SET sealed=? WHERE id=?", (ct, number))
        return number

    def _append(self, m, origin, fingerprint, spans):
        chat = self.tag("chat", m.chat).hex()
        require(len(spans) <= 200)
        pieces = []
        ids = []
        pos = 0
        for s in validate_spans(m.text, spans):
            require(s.kind in KINDS)
            ref = None
            if s.kind in ("姓名", "敏感"):
                identity = m.identities.get((s.start, s.end)) if s.kind == "姓名" else None
                ref = ["known", identity] if identity else ["unknown", origin.hex(), s.start, s.end]
            num = self._field(s.kind, m.text[s.start : s.end], ref)
            pieces.extend((m.text[pos : s.start], f"「{s.kind}{num:02}」"))
            ids.append(num)
            pos = s.end
        pieces.append(m.text[pos:])
        seq = self.db.execute(
            "INSERT INTO messages(chat,origin,fingerprint,at,body) VALUES (?,?,?,?,?)",
            (chat, origin, fingerprint, m.at, "".join(pieces)),
        ).lastrowid
        self.db.executemany(
            "INSERT INTO occurrence(seq,slot,field) VALUES(?,?,?)",
            [(seq, i, n) for i, n in enumerate(ids)],
        )

    def ingest(self, messages, model, keywords=(), *, review):
        """Call immediately from the trusted plaintext source. Acknowledge only after commit."""
        require(0 < len(messages) <= 256)
        fresh = {}
        with self.writer:
            for m in messages:
                require(type(m) is Message and type(m.text) is str and 0 < len(m.text) <= 16384)
                require(all(type(s) is str and 0 < len(s) <= 512 for s in (m.chat, m.source_id)))
                require(type(m.at) is int and 0 <= m.at < 253402214400)
                require(all(type(v) is str and v for v in m.identities.values()))
                origin = self.tag("origin", m.chat, m.source_id)
                fp = self.tag("body", m.at, m.text)
                with self.lock:
                    old = self.db.execute(
                        "SELECT fingerprint FROM messages WHERE origin=?", (origin,)
                    ).fetchone()
                if old:
                    require(hmac.compare_digest(fp, old[0]))
                elif origin in fresh:
                    require(fresh[origin][1] == fp)
                else:
                    fresh[origin] = (m, fp)
            if not fresh:
                return 0
            predictions = recognize([m.text for m, _ in fresh.values()], model, tuple(keywords))
            masked = []
            for (m, _), spans in zip(fresh.values(), predictions, strict=True):
                require(len(spans) <= 200)
                parts = []
                pos = 0
                for s in validate_spans(m.text, spans):
                    parts.extend((m.text[pos : s.start], f"「{s.kind}」"))
                    pos = s.end
                parts.append(m.text[pos:])
                masked.append("".join(parts))
            require(review(masked) is True)
            with self.atomic():
                for (origin, (m, fp)), spans in zip(fresh.items(), predictions, strict=True):
                    self._append(m, origin, fp, spans)
        return len(fresh)

    def chats(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT chat, count(*) AS count FROM messages GROUP BY chat ORDER BY min(seq)"
            )
            return {"library": self.library, "chats": [dict(r) for r in rows]}

    def scope(
        self,
        chat,
        *,
        after=0,
        until=2**53,
        start=0,
        end=2**53,
        kinds=(),
        numbers=(),
        occurrences=(),
        limit=201,
    ):
        require(type(chat) is str and len(chat) == 64)
        require(all(type(x) is int and 0 <= x <= 2**53 for x in (after, until, start, end, limit)))
        require(after < until and start < end and 1 <= limit <= 201)
        args = [chat, after, until, start, end]
        where = "m.chat=? AND m.seq>? AND m.seq<=? AND m.at>=? AND m.at<?"
        for column, values, typ in [
            ("f.kind", kinds, str),
            ("f.id", numbers, int),
            ("o.id", occurrences, int),
        ]:
            require(type(values) in (list, tuple) and len(values) <= 200)
            if values:
                require(
                    all(
                        type(v) is typ and (v in KINDS if typ is str else 0 < v < 2**53)
                        for v in values
                    )
                )
                where += f" AND {column} IN (" + ",".join("?" for _ in values) + ")"
                args.extend(values)
        with self.lock:
            return [
                dict(r)
                for r in self.db.execute(
                    """SELECT o.id AS occurrence,m.seq,m.at,o.slot,f.kind,f.id AS number
                FROM messages m JOIN occurrence o ON o.seq=m.seq JOIN fields f ON f.id=o.field
                WHERE """
                    + where
                    + " ORDER BY m.seq,o.slot LIMIT ?",
                    [*args, limit],
                )
            ]

    def read(self, library, chat, after=0, count=50):
        require(library == self.library and type(chat) is str and len(chat) == 64)
        require(
            type(count) is int and 1 <= count <= 100 and type(after) is int and 0 <= after < 2**53
        )
        with self.lock:
            rows = self.db.execute(
                "SELECT seq,at,body FROM messages WHERE chat=? AND seq>? ORDER BY seq LIMIT ?",
                (chat, after, count),
            )
            result = []
            for row in rows:
                fields = self.scope(chat, after=row["seq"] - 1, until=row["seq"])
                require(len(fields) <= 200)
                result.append({**dict(row), "fields": fields})
            return result

    def _release(self, chat, scope):
        # Only reachable through the broker's atomic consumption of a grant.
        current = self.scope(chat, occurrences=[v["occurrence"] for v in scope])
        require(current == scope)
        output = []
        for item in scope:
            number = item["number"]
            row = self.db.execute(
                "SELECT lookup,nonce,sealed FROM fields WHERE id=? AND kind=?",
                (number, item["kind"]),
            ).fetchone()
            require(row is not None)
            tag, nonce, ct = row
            aad = pack(self.library, number, item["kind"], tag.hex())
            raw = self.aead.decrypt(nonce, ct, aad).decode()
            output.append({**item, "value": raw})
        return output

    def audit(self, req, outcome, items):
        # Explicit metadata allow-list. Never serialize a release response or reason.
        scope = [[r["seq"], r["occurrence"], r["number"], r["kind"]] for r in items]
        self.db.execute(
            """INSERT INTO audit(at,request,agent,destination,session,chat,outcome,scope)
                         VALUES(?,?,?,?,?,?,?,?)""",
            (
                int(time.time()),
                req.rid,
                req.peer.agent,
                req.peer.destination,
                req.peer.session,
                req.chat,
                outcome,
                json.dumps(scope, ensure_ascii=False),
            ),
        )
