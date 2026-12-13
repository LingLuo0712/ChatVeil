"""Runtime filtering for the fixed Windows dataset. No decryption on read or toggle."""

import hmac
import json

from .categories import ALL
from .vault import Vault, pack, require
from .win_fixture import TEXTS


def checked(values):
    require(type(values) in (set, frozenset, list, tuple))
    selected = frozenset(values)
    require(selected <= ALL)
    return selected


def protected(kind, related, enabled):
    return kind in enabled or bool(enabled.intersection(related))


class PreviewVault(Vault):
    """Keep all detected fields encrypted. Only the built-in source can supply clear text."""

    def __init__(self, home, master, *, create=False):
        super().__init__(home, master, create=create)
        try:
            if create:
                with self.atomic():
                    self.db.execute(
                        "CREATE TABLE filters(id INTEGER PRIMARY KEY CHECK(id=1),disabled BLOB NOT NULL,mac BLOB NOT NULL)"
                    )
                    self.db.execute(
                        "CREATE TABLE layout(seq INTEGER PRIMARY KEY REFERENCES messages,positions BLOB NOT NULL,mac BLOB NOT NULL)"
                    )
                    self._write(ALL)
            self.enabled = self._load()
        except BaseException:
            self.close()
            raise

    def _load(self):
        row = self.db.execute("SELECT disabled,mac FROM filters WHERE id=1").fetchone()
        require(row and hmac.compare_digest(row[1], self.tag("filters", row[0].hex())))
        return ALL - checked(json.loads(row[0]))

    def _write(self, enabled):
        data = pack(*sorted(ALL - enabled))
        self.db.execute(
            "INSERT OR REPLACE INTO filters VALUES(1,?,?)", (data, self.tag("filters", data.hex()))
        )

    def save_filters(self, values):
        selected = checked(values)
        with self.lock:
            with self.atomic():
                self._write(selected)
            self.enabled = selected

    def _append(self, m, origin, fingerprint, spans):
        index = int(m.source_id)
        require(m.chat == "synthetic" and 0 <= index < len(TEXTS) and m.text == TEXTS[index])
        super()._append(m, origin, fingerprint, spans)
        seq = self.db.execute("SELECT seq FROM messages WHERE origin=?", (origin,)).fetchone()[0]
        data = pack(index, [[s.start, s.end, s.kind, s.related] for s in spans])
        mac = self.tag("layout", seq, data.hex(), m.text)
        self.db.execute("INSERT INTO layout VALUES(?,?,?)", (seq, data, mac))

    def _layout(self, seq):
        data, mac = self.db.execute(
            "SELECT positions,mac FROM layout WHERE seq=?", (seq,)
        ).fetchone()
        index, items = json.loads(data)
        text = TEXTS[index]
        require(hmac.compare_digest(mac, self.tag("layout", seq, data.hex(), text)))
        return text, items

    def _render(self, row, fields, enabled):
        text, items = self._layout(row["seq"])
        require(len(items) == len(fields))
        chunks = []
        visible = []
        cursor = 0
        for slot, ((start, end, kind, related), info) in enumerate(zip(items, fields, strict=True)):
            require(info["slot"] == slot and info["kind"] == kind)
            if protected(kind, related, enabled):
                chunks.extend((text[cursor:start], f"「{kind}{info['number']:02}」"))
                cursor = end
                visible.append(info)
        chunks.append(text[cursor:])
        return {**row, "body": "".join(chunks), "fields": visible}

    def scope(self, chat, **kwargs):
        # Only protected occurrences can be included in a new approval or redeemed.
        with self.lock:
            fields = super().scope(chat, **kwargs)
            self.enabled = self._load()
            result = []
            for f in fields:
                _, items = self._layout(f["seq"])
                _, _, kind, related = items[f["slot"]]
                require(f["kind"] == kind)
                if protected(kind, related, self.enabled):
                    result.append(f)
            return result

    def _project(self, chat, after, count, enabled):
        require(type(chat) is str and len(chat) == 64)
        require(
            type(count) is int and 1 <= count <= 100 and type(after) is int and 0 <= after < 2**53
        )
        rows = self.db.execute(
            "SELECT seq,at FROM messages WHERE chat=? AND seq>? ORDER BY seq LIMIT ?",
            (chat, after, count),
        )
        output = []
        for row in rows:
            fields = super().scope(chat, after=row["seq"] - 1, until=row["seq"])
            output.append(self._render(row, fields, enabled))
        return output

    def read(self, library, chat, after=0, count=50):
        # The gateway cannot pass a different policy, even via extra keyword arguments.
        with self.lock:
            require(library == self.library)
            return self._project(chat, after, count, self._load())

    def local_preview(self, values):
        with self.lock:
            chats = self.chats()["chats"]
            if not chats:
                return []
            return [r["body"] for r in self._project(chats[0]["chat"], 0, 100, checked(values))]


def apply_local(broker, selected):
    selected = checked(selected)
    access = broker.access
    with access.lock, broker.vault.lock:
        if selected == broker.vault._load():
            return
        # Invalidate any snapshot issued under the previous policy, including
        # a selection for which an OS challenge is currently displayed.
        for request in access.requests.values():
            if request.state in ("pending", "approved"):
                access._finish(request, "denied")
        broker.vault.save_filters(selected)
