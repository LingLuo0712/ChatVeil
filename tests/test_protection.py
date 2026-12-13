import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from chatveil.channel import Channel
from chatveil.detection import detect
from chatveil.service import Broker
from chatveil.source import submit
from chatveil.spans import Span
from chatveil.vault import Message, Vault, Refused


class Protection(unittest.TestCase):
    def test_mixed_prediction_does_not_expand_number(self):
        text = "联系13800000000或13900000000"
        fields = detect(text, [Span(0, len(text), "姓名")])
        self.assertEqual(
            [text[s.start : s.end] for s in fields if s.kind == "电话"],
            ["13800000000", "13900000000"],
        )
        self.assertEqual("".join(text[s.start : s.end] for s in fields), text)
        self.assertEqual([s.kind for s in fields], ["敏感", "电话", "敏感", "电话"])

    def test_source_preview_rejection_and_socket_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Vault(tmp, os.urandom(32), create=True)
            self.addCleanup(db.close)
            broker = Broker(db, None)
            path = Path(tmp) / "local"
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(str(path))
                server.listen(2)

                def handle():
                    for _ in range(2):
                        wire, _ = server.accept()
                        with wire:
                            try:
                                broker.handle(
                                    wire,
                                    dict(
                                        roles={str(os.getuid()): "source"},
                                        agent="demo",
                                        destination="demo",
                                    ),
                                )
                            except EOFError:
                                pass

                thread = threading.Thread(target=handle, daemon=True)
                thread.start()
                wire = Channel(path)
                self.assertEqual(wire.call("pending"), {"state": "denied"})
                wire.close()
                broker.review.timeout = 0.05
                with patch("chatveil.vault.recognize", return_value=[[Span(0, 2, "姓名")]]):
                    with self.assertRaises(Refused):
                        submit(path, [Message("a", "b", 100, "小明")])
                self.assertEqual(db.chats()["chats"], [])
                self.assertEqual(db.db.execute("SELECT count(*) FROM fields").fetchone()[0], 0)
                thread.join(3)
                self.assertFalse(thread.is_alive())
