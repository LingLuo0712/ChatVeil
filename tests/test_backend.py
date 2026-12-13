import secrets
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidTag

from chatveil.approval import Approvals
from chatveil.detection import detect
from chatveil.review import Review
from chatveil.service import Broker
from chatveil.spans import Span
from chatveil.vault import Message, Peer, Refused, Vault

PHONE = "13800000000"
TEXT = "🌙联系林星禾，电话" + PHONE + "，原样「姓名01」。"
PEER = Peer("agentA", "hostA", "s1")


def message(i, person=None):
    return Message("原始会话", f"原始消息{i}", 100 + i, TEXT, {(3, 6): person} if person else {})


def fake(texts, *args):
    return [detect(text, [Span(3, 6, "姓名")]) for text in texts]


class Backend(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = secrets.token_bytes(32)
        self.v = Vault(self.root, self.key, create=True)
        self.addCleanup(self.v.close)
        self.now = 0
        self.api = Approvals(self.v, clock=lambda: self.now)
        self.model = patch("chatveil.vault.recognize", side_effect=fake)
        self.model.start()
        self.addCleanup(self.model.stop)
        self.add(message(1, "alice"))
        self.lib = self.v.library
        self.chat = self.v.chats()["chats"][0]["chat"]

    def add(self, *batch):
        return self.v.ingest(batch, None, review=lambda _: True)

    def request(self, **filters):
        return self.api.request(PEER, self.lib, self.chat, "只用一次", **filters)["request_id"]

    def test_stability_opaque_metadata_and_reopen(self):
        self.add(message(2, "alice"), message(3, "bob"), message(4), message(5))
        self.assertEqual(self.add(message(1), message(4)), 0)
        rows = self.v.read(self.lib, self.chat)
        self.assertEqual([r["seq"] for r in rows], [1, 2, 3, 4, 5])
        self.assertEqual(
            [f["number"] for r in rows for f in r["fields"]], [1, 2, 1, 2, 3, 2, 4, 2, 5, 2]
        )
        self.assertEqual(rows[0]["body"], "🌙联系「姓名01」，电话「电话02」，原样「姓名01」。")
        self.assertEqual(len(set(r[0] for r in self.v.db.execute("SELECT nonce FROM fields"))), 5)
        db = Vault(self.root, self.key)
        self.assertEqual(db.read(self.lib, self.chat), rows)
        db.close()
        with self.assertRaises(Refused):
            Vault(self.root, secrets.token_bytes(32))
        with self.assertRaises(FileExistsError):
            Vault(self.root, self.key, create=True)
        other = Vault(self.root / "other", self.key, create=True)
        self.assertNotEqual(other.library, self.lib)
        with self.assertRaises(Refused):
            other.read(self.lib, self.chat)
        other.close()
        for word in ["林星禾", PHONE, "原始消息", "原始会话", "alice"]:
            self.assertNotIn(word.encode(), (self.root / "vault.sqlite3").read_bytes())

    def test_batch_failure_and_retry(self):
        with self.assertRaises(Refused):
            self.add(Message("原始会话", "原始消息1", 101, "改写内容"))
        with self.assertRaises(Refused):
            self.v.ingest([message(2)], None, review=lambda _: False)
        with (
            patch("chatveil.vault.recognize", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.add(message(2))
        with (
            patch.object(self.v, "_append", side_effect=[None, RuntimeError()]),
            self.assertRaises(RuntimeError),
        ):
            self.add(message(2), message(3))
        with (
            patch("chatveil.vault.secrets.token_bytes", return_value=b"n" * 12),
            self.assertRaises(sqlite3.IntegrityError),
        ):
            self.add(message(2), message(3))
        self.assertEqual(self.v.db.execute("SELECT count(*) FROM fields").fetchone()[0], 2)
        self.assertEqual(len(self.v.read(self.lib, self.chat)), 1)
        self.assertEqual(self.add(message(2), message(3)), 2)
        self.assertEqual(self.v.read(self.lib, self.chat, 1, 1)[0]["fields"][0]["number"], 3)

    def test_selection_and_audit(self):
        self.add(message(2))
        rid = self.request(kinds=["电话"], numbers=[2], start=101, end=102, after=0, until=2)
        snapshot = self.api.pending()[0]
        self.assertEqual(len(snapshot["items"]), 1)
        snapshot["items"][0]["occurrence"] = 1
        self.add(message(3))
        for bad in [[1], [2, 6], [2, 2], [True]]:
            with self.assertRaises(Refused):
                self.api.decide(rid, bad, lambda: True)
        self.api.decide(rid, [2], lambda: True)
        for p in [
            Peer("other", "hostA", "s1"),
            Peer("agentA", "other", "s1"),
            Peer("agentA", "hostA", "s2"),
        ]:
            with self.assertRaises(Refused):
                self.api.status(p, rid, True)
        self.assertEqual(self.api.status(PEER, rid), {"state": "approved"})
        with patch.object(self.v, "_release", wraps=self.v._release) as read:
            with ThreadPoolExecutor(8) as pool:
                results = list(pool.map(lambda _: self.api.status(PEER, rid, True), range(8)))
            self.assertEqual(read.call_count, 1)
        self.assertEqual([f["value"] for r in results for f in r.get("fields", [])], [PHONE])
        history = list(map(tuple, self.v.db.execute("SELECT * FROM audit")))
        self.assertEqual([row[-2] for row in history], ["pending", "approved", "released"])
        self.assertNotIn(PHONE, str(history))
        self.assertNotIn("只用一次", str(history))

    def test_denial_timeout_and_pause(self):
        for sel, auth in [([], lambda: True), ([1], lambda: False), ([1], lambda: 1 / 0)]:
            rid = self.request()
            self.assertEqual(self.api.decide(rid, sel, auth), "denied")
            self.assertEqual(self.api.status(PEER, rid, True), {"state": "denied"})
        rid = self.request()
        self.api.decide(rid, [1], lambda: True)
        self.now = 120
        self.assertEqual(self.api.status(PEER, rid, True), {"state": "expired"})
        rid = self.request()
        self.api.pause(True)
        self.api.pause(False)
        self.assertEqual(self.api.status(PEER, rid, True), {"state": "denied"})
        with self.assertRaises(Refused):
            self.api.decide(rid, [1], lambda: True)

    def test_modified_ciphertext_releases_nothing(self):
        rid = self.request()
        self.api.decide(rid, [1, 2], lambda: True)
        self.v.db.execute("UPDATE fields SET sealed=zeroblob(32) WHERE id=2")
        with self.assertRaises(Refused):
            self.api.status(PEER, rid, True)
        self.assertEqual(self.api.status(PEER, rid, True), {"state": "failed"})

    def test_gateway_cannot_grant_submit_or_expand(self):
        broker = Broker(self.v, None)
        for name in ["submit", "decide", "pause", "review", "pending", "decrypt", "_release"]:
            with self.assertRaises((Refused, ValueError)):
                broker.dispatch("gateway", PEER, name, {}, lambda: True)
        with self.assertRaises(Refused):
            self.request(numbers=[999])
        with self.assertRaises(Refused):
            self.request(kinds=["姓名", "raw"])
        with self.assertRaises(Refused):
            self.request(occurrences=[True])
        self.assertFalse(Review(0.001).submit(["masked"]))

    def test_tampered_mapping_binding(self):
        self.v.db.execute("UPDATE fields SET lookup=randomblob(32) WHERE id=1")
        with self.assertRaises(InvalidTag):
            self.v._release(self.chat, self.v.scope(self.chat, numbers=[1]))
