"""Check disclosure policy against synthetic inputs. No real profile or credentials."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chatveil.categories import ALL
from chatveil.detection import detect, urls
from chatveil.filtering import PreviewVault, apply_local, protected
from chatveil.service import Broker
from chatveil.spans import Span
from chatveil.vault import Refused
from chatveil.win_fixture import TEXTS
from chatveil.windows import Gateway, ingest_fixture


def candidates(texts, root, keywords):
    return [
        detect(t, [Span(0, 1, "敏感")] if i == 2 else [], keywords) for i, t in enumerate(texts)
    ]


class Filters(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "db"
        self.key = os.urandom(32)
        self.db = PreviewVault(self.home, self.key, create=True)
        self.addCleanup(self.db.close)
        self.broker = Broker(self.db, None)
        self.gateway = Gateway(self.broker, True)
        with (
            patch("chatveil.vault.recognize", side_effect=candidates),
            patch.object(self.broker, "preview", return_value=True),
        ):
            self.assertEqual(ingest_fixture(self.broker), len(TEXTS))
        self.scope = dict(library=self.db.library, chat=self.db.chats()["chats"][0]["chat"])

    def rows(self):
        return self.gateway.call("read", **self.scope)["messages"]

    def test_every_switch_and_restore(self):
        initial = self.rows()
        self.assertEqual(self.db.enabled, ALL)
        self.assertEqual({f["kind"] for r in initial for f in r["fields"]}, ALL)
        for kind in ALL:
            with self.subTest(kind=kind):
                apply_local(self.broker, ALL - {kind})
                self.assertNotIn(kind, {f["kind"] for r in self.rows() for f in r["fields"]})
                self.assertNotEqual(self.rows(), initial)
        apply_local(self.broker, set())
        self.assertEqual([r["body"] for r in self.rows()], list(TEXTS))
        self.assertFalse(any(r["fields"] for r in self.rows()))
        apply_local(self.broker, ALL)
        self.assertEqual(self.rows(), initial)

    def test_url_change_no_decrypt_no_cleartext_and_reopen(self):
        with patch.object(self.db, "_release", side_effect=AssertionError):
            self.assertNotIn("example.org", str(self.rows()))
            apply_local(self.broker, ALL - {"链接"})
            self.assertIn("www.example.org/guide", str(self.rows()))
            self.assertNotIn("demo@example.invalid", str(self.rows()))
        self.assertNotIn(b"www.example.org", (self.home / "vault.sqlite3").read_bytes())
        self.db.close()
        db = PreviewVault(self.home, self.key)
        self.addCleanup(db.close)
        self.assertEqual(db.enabled, ALL - {"链接"})
        self.assertIn("example.net/path", str(db.read(**self.scope)))
        db.save_filters(ALL)
        self.assertNotIn("example.net/path", str(db.read(**self.scope)))

    def test_scope_and_revocation(self):
        def request():
            return self.gateway.call("request", **self.scope, kinds=["电话"], reason="测试")[
                "request_id"
            ]

        rid = request()
        pending = request()
        phone = next(f for f in self.rows()[0]["fields"] if f["kind"] == "电话")
        self.broker.access.decide(rid, [phone["occurrence"]], lambda: True)
        apply_local(self.broker, ALL - {"电话"})
        for r in (rid, pending):
            self.assertEqual(
                self.gateway.call("status", request_id=r, collect=True), {"state": "denied"}
            )
        with self.assertRaises(Refused):
            request()
        with self.assertRaises(Refused):
            self.gateway.call("save_filters", enabled=[])
        with self.assertRaises(TypeError):
            self.gateway.call("read", **self.scope, enabled=[])
        with self.assertRaises(Refused):
            apply_local(self.broker, ["wrong"])

    def test_tampered_preferences_fail_closed(self):
        self.db.db.execute("UPDATE filters SET disabled=x'5b5d'")
        self.db.db.execute("UPDATE filters SET mac=zeroblob(32)")
        with self.assertRaises(Refused):
            self.rows()

    def test_url_forms_and_overlaps(self):
        text = "网址 https://a.example.org/p?q=1#top，www.example.com/test。试试 example.net/a，邮箱 a@b.example.org。"
        self.assertEqual(
            [text[s.start : s.end] for s in urls(text)],
            ["https://a.example.org/p?q=1#top", "www.example.com/test", "example.net/a"],
        )
        (span,) = detect("https://example.invalid/share/13800000000", [])
        self.assertTrue(protected(span.kind, span.related, {"电话"}))
        self.assertTrue(protected(span.kind, span.related, {"链接"}))
        self.assertFalse(protected(span.kind, span.related, {"邮箱"}))

    @unittest.skipUnless(os.getenv("CHATVEIL_TEST_GUI") == "1", "dedicated test display")
    def test_dialog_cancel_and_confirm(self):
        from chatveil.settings import FilterDialog, tk

        root = tk.Tk()
        self.addCleanup(root.destroy)
        dialog = FilterDialog(root, self.broker)
        root.update_idletasks()
        self.assertEqual(len(dialog.flags), 16)
        dialog.choose(set())
        self.assertIn("13800000000", dialog.preview.get("1.0", "end"))
        with patch("chatveil.settings.messagebox.askyesno", return_value=False):
            dialog.save()
        self.assertNotIn("13800000000", str(self.rows()))
        dialog.choose(ALL - {"电话"})
        with patch("chatveil.settings.messagebox.askyesno", return_value=True):
            dialog.save()
        self.assertIn("13800000000", str(self.rows()))
