"""Bounded, length-prefixed local protocol. No pickle or remote transport."""

import json
import socket
import struct
import threading


def receive(sock):
    def read(n):
        result = bytearray()
        while len(result) < n:
            piece = sock.recv(min(n - len(result), 65536))
            if not piece:
                raise EOFError()
            result.extend(piece)
        return result

    (size,) = struct.unpack("!I", read(4))
    if not 0 < size <= 2**22:
        raise ValueError()
    return json.loads(read(size))


def send(sock, data):
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    if len(encoded) > 2**22:
        raise ValueError()
    sock.sendall(struct.pack("!I", len(encoded)) + encoded)


class Channel:
    """No implicit reconnect or retry of one-time operations."""

    def __init__(self, path):
        self.lock = threading.Lock()
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(540)
        self.sock.connect(str(path))

    def call(self, action, **kwargs):
        with self.lock:
            try:
                send(self.sock, {"action": action, "args": kwargs})
                return receive(self.sock)
            except Exception:
                self.close()
                raise

    def close(self):
        self.sock.close()
