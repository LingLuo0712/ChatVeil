"""Linux broker. The uid-to-role mapping is local policy, never supplied via MCP."""

import argparse
import json
import os
import secrets
import socket
import struct
import subprocess
import threading
from pathlib import Path

from .approval import Approvals
from .channel import receive, send
from .review import Review
from .sandbox import restrict
from .vault import Message, Peer, Vault, require


def authenticate(pid, uid):
    stat = Path(f"/proc/{pid}/stat").read_text()
    start = int(stat.rsplit(")", 1)[1].split()[19])
    return (
        subprocess.run(
            [
                "/usr/bin/pkcheck",
                "--action-id",
                "org.chatveil.release",
                "--process",
                f"{pid},{start},{uid}",
                "--allow-user-interaction",
            ],
            env={"PATH": "/usr/bin:/bin"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=False,
        ).returncode
        == 0
    )


class Broker:
    def __init__(self, vault, model, keywords=()):
        self.vault = vault
        self.access = Approvals(vault)
        self.review = Review()
        self.model = model
        self.keywords = tuple(keywords)

    def preview(self, rows):
        return not self.access.paused and self.review.submit(rows) and not self.access.paused

    def dispatch(self, role, peer, action, args, auth):
        require(type(args) is dict)
        if role == "ui":
            if action == "pending":
                return {
                    "paused": self.access.paused,
                    "requests": self.access.pending(),
                    "preview": self.review.pending(),
                }
            if action == "review":
                self.review.resolve(args["batch"], args["allow"])
                return {"ok": True}
            if action == "decide":
                return {"state": self.access.decide(args["request_id"], args["selection"], auth)}
            if action == "pause":
                self.access.pause(args["paused"])
                if self.access.paused:
                    self.review.cancel()
                return {"paused": self.access.paused}
        require(not self.access.paused)
        if role == "source" and action == "submit":
            messages = []
            for item in args["messages"]:
                refs = {(a, b): ref for a, b, ref in item.get("identities", [])}
                messages.append(
                    Message(item["chat"], item["source_id"], item["at"], item["text"], refs)
                )
            return {
                "added": self.vault.ingest(messages, self.model, self.keywords, review=self.preview)
            }
        require(role == "gateway")
        if action == "query":
            return self.vault.chats()
        if action == "read":
            return {"messages": self.vault.read(**args)}
        if action == "request":
            return self.access.request(peer, **args)
        if action == "status":
            return self.access.status(peer, **args)
        raise ValueError()

    def handle(self, sock, policy):
        pid, uid, _ = struct.unpack(
            "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        role = policy["roles"].get(str(uid))
        require(role in ("ui", "source", "gateway"))
        peer = Peer(policy["agent"], policy["destination"], secrets.token_hex(16))
        while True:
            message = receive(sock)
            try:
                response = self.dispatch(
                    role, peer, message["action"], message["args"], lambda: authenticate(pid, uid)
                )
                if self.access.paused and role != "ui":
                    response = {"state": "denied"}
            except Exception:
                response = {"state": "denied"}
            send(sock, response)
            del message, response


def serve(broker, path, policy):
    slots = threading.BoundedSemaphore(12)

    def connection(sock):
        try:
            with sock:
                sock.settimeout(600)
                broker.handle(sock, policy)
        except Exception:
            pass
        finally:
            slots.release()

    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        os.chmod(path, 0o660)
        server.listen(8)
        server.settimeout(1)
        restrict(local=True)
        while True:
            broker.access.tick()
            try:
                sock, _ = server.accept()
            except TimeoutError:
                continue
            if slots.acquire(blocking=False):
                threading.Thread(target=connection, args=(sock,), daemon=True).start()
            else:
                sock.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("policy", type=Path)
    parser.add_argument("--init", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    policy = json.loads(args.policy.read_text())
    roles = policy["roles"]
    require(os.getuid() != 0 and sorted(roles.values()) == ["gateway", "source", "ui"])
    require(all(str(int(k)) == k and int(k) > 0 and int(k) != os.getuid() for k in roles))
    require(
        all(
            type(policy[k]) is str and policy[k].isprintable() and 0 < len(policy[k]) <= 64
            for k in ("agent", "destination")
        )
    )
    home = Path(policy["home"])
    path = Path(policy["socket"])
    require(path.parent.stat().st_uid == os.getuid() and not path.parent.stat().st_mode & 0o022)
    creds = Path(os.environ["CREDENTIALS_DIRECTORY"])
    key = (creds / "master").read_bytes()
    vault = Vault(home, key, create=args.init)
    del key
    if args.init:
        vault.close()
        return
    keywords = (
        (creds / "keywords").read_text().splitlines() if (creds / "keywords").exists() else ()
    )
    broker = Broker(vault, policy["model"], keywords)
    serve(broker, path, policy)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("ChatVeil unavailable") from None
