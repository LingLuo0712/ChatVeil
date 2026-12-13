"""Hermetic Windows checks. Never prompts for biometrics or registers a credential."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chatveil.vault import Message, Refused, Vault
from chatveil.win_fixture import TEXTS, KEYWORDS
from chatveil.filtering import PreviewVault
from chatveil.categories import ALL
from chatveil.win_identity import check_private, protected_key, verify


class WindowsGate(unittest.TestCase):
    def test_missing_credential_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(verify(0, Path(tmp) / "missing", "test", "req", [1]))

    def test_cannot_load_arbitrary_input(self):
        from chatveil.recognition import model_batch
        from chatveil.spans import ReviewRequired

        with (
            patch("chatveil.recognition.os") as platform,
            patch("chatveil.recognition.subprocess.run") as run,
        ):
            platform.name = "nt"
            with self.assertRaises(ReviewRequired):
                model_batch(["another synthetic sample"], ".")
            run.assert_not_called()


@unittest.skipUnless(os.name == "nt", "native Windows only")
class WindowsIntegration(unittest.TestCase):
    def test_dpapi_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile"
            path.mkdir()
            check_private(path, initialize=True)
            keyfile = path / "test.dpapi"
            key = protected_key(keyfile, create=True)
            self.assertNotIn(key, keyfile.read_bytes())
            self.assertEqual(key, protected_key(keyfile, create=False))
            with self.assertRaises(FileExistsError):
                protected_key(keyfile, create=True)
            db = Vault(path, key, create=True)
            lib = db.library
            db.close()
            db = Vault(path, protected_key(keyfile, create=False))
            self.assertEqual(db.library, lib)
            db.close()
            with self.assertRaises(Refused):
                Vault(path, os.urandom(32))
            keyfile.write_bytes(b"corrupt")
            with self.assertRaises(Exception):
                protected_key(keyfile, create=False)

    def test_native_client_loads(self):
        from fido2.client.windows import WindowsClient
        from chatveil.win_identity import server

        self.assertIsInstance(WindowsClient.is_available(), bool)
        self.assertEqual(server().rp.id, "chatveil.localhost")

    @unittest.skipUnless(os.getenv("CHATVEIL_WEIGHTS"), "needs verified model")
    def test_windows_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = PreviewVault(Path(tmp) / "fixture", os.urandom(32), create=True)
            try:
                messages = [Message("synthetic", str(i), 100 + i, t) for i, t in enumerate(TEXTS)]
                self.assertEqual(
                    db.ingest(
                        messages, os.environ["CHATVEIL_WEIGHTS"], KEYWORDS, review=lambda _: True
                    ),
                    len(TEXTS),
                )
                rows = db.read(db.library, db.chats()["chats"][0]["chat"])
                self.assertEqual(len(rows), len(TEXTS))
                self.assertNotIn("example.org/guide", str(rows))
                self.assertEqual({f["kind"] for r in rows for f in r["fields"]}, ALL)
                db.save_filters(ALL - {"链接"})
                self.assertIn(
                    "www.example.org/guide",
                    str(db.read(db.library, db.chats()["chats"][0]["chat"])),
                )
                for value in ("林星禾", "13800000000", "demo@example.invalid"):
                    self.assertNotIn(value, str(rows))
            finally:
                db.close()
