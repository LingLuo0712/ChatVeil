"""Transient local review gate until unattended export is safe to enable."""

import secrets
from threading import Event, Lock

from .vault import require


class Review:
    def __init__(self, timeout=180):
        self.timeout = timeout
        self.lock = Lock()
        self.current = None

    def submit(self, rows):
        # Only proposed masked messages are displayed. No field release permission.
        event = Event()
        token = secrets.token_hex(16)
        with self.lock:
            require(self.current is None)
            self.current = (token, rows, event)
            self.allowed = False
        try:
            signalled = event.wait(self.timeout)
            with self.lock:
                return signalled and self.allowed
        finally:
            with self.lock:
                self.current = None

    def pending(self):
        with self.lock:
            if self.current and not self.current[2].is_set():
                return {"batch": self.current[0], "masked": self.current[1]}

    def resolve(self, batch, allow):
        with self.lock:
            require(self.current and self.current[0] == batch and not self.current[2].is_set())
            self.allowed = allow is True
            self.current[2].set()

    def cancel(self):
        with self.lock:
            if self.current:
                self.allowed = False
                self.current[2].set()
