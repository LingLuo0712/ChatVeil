import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from chatveil.recognition import recognize
from chatveil.service import authenticate
from chatveil.spans import ReviewRequired


class Runtime(unittest.TestCase):
    def test_seccomp(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import socket
from chatveil.sandbox import restrict
restrict(local=True)
socket.socket(socket.AF_UNIX).close()
for family in [socket.AF_INET,socket.AF_INET6]:
    try: socket.socket(family)
    except PermissionError: pass
    else: raise SystemExit(2)
restrict(files=True)
try: open('/dev/null')
except PermissionError: pass
else: raise SystemExit(3)
""",
            ]
        )
        self.assertEqual(result.returncode, 0)

    def test_model_failures_no_rule_only_fallback(self):
        with self.assertRaises(ReviewRequired):
            recognize(["虚构"], "/nonexistent")
        with patch("chatveil.recognition.subprocess.run", return_value=Mock(stdout=b"[]")):
            with self.assertRaises(ReviewRequired):
                recognize(["虚构"], "/nonexistent")

    def test_auth_command_includes_subject(self):
        with patch("chatveil.service.subprocess.run", return_value=Mock(returncode=1)) as run:
            self.assertFalse(authenticate(os.getpid(), os.getuid()))
            argv = run.call_args.args[0]
            self.assertIn("org.chatveil.release", argv)
            self.assertEqual(argv[4].split(",")[::2], [str(os.getpid()), str(os.getuid())])

    @unittest.skipUnless(os.environ.get("CHATVEIL_TEST_GUI") == "1", "needs private test display")
    def test_ui_no_preselection(self):
        from chatveil.popup import Panel, tk

        root = tk.Tk()
        self.addCleanup(root.destroy)
        wire = Mock()
        wire.call.return_value = {
            "paused": False,
            "requests": [
                {
                    "request_id": "r",
                    "items": [dict(at=100, seq=1, slot=0, number=1, kind="姓名", occurrence=9)],
                    "agent": "a",
                    "destination": "d",
                    "chat": "c",
                    "reason": "demo",
                    "expires_in": 30,
                }
            ],
        }
        panel = Panel(root, wire)
        root.update_idletasks()
        self.assertFalse(panel.selected[9].get())
        self.assertTrue(panel.approve.instate(["disabled"]))
        panel.clear()
        panel.preview({"batch": "b", "masked": ["「姓名01」"]})
        root.update_idletasks()
