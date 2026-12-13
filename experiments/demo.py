"""Synthetic only. Mock OS authentication exists solely in this in-process test."""

import argparse
import asyncio
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from chatveil.service import Broker
from chatveil.vault import Vault


def previewed(broker, model):
    messages = [
        {
            "chat": "synthetic",
            "source_id": str(i),
            "at": 100 + i,
            "text": "我叫林星禾，电话13800000000。",
            "identities": [[2, 5, "one"]],
        }
        for i in range(2)
    ]

    def submit():
        return broker.dispatch("source", None, "submit", {"messages": messages}, None)

    with ThreadPoolExecutor(1) as pool:
        work = pool.submit(submit)
        while not work.done():
            preview = broker.review.pending()
            if preview:
                assert all("林星禾" not in x and "13800000000" not in x for x in preview["masked"])
                assert not broker.vault.chats()["chats"]
                broker.dispatch(
                    "ui", None, "review", {"batch": preview["batch"], "allow": True}, None
                )
                break
            time.sleep(0.02)
        assert work.result() == {"added": 2}
    assert submit() == {"added": 0}


async def check(broker, path):
    config = StdioServerParameters(
        command=sys.executable, args=["-m", "chatveil.gateway", str(path)]
    )
    async with stdio_client(config) as streams, ClientSession(*streams) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == {
            "query",
            "read",
            "request",
            "status",
        }

        async def call(name, **kw):
            result = await client.call_tool(name, kw)
            assert not result.isError
            return json.loads(result.content[0].text)

        info = await call("query")
        chat = info["chats"][0]
        assert chat["count"] == 2
        scope = dict(library=info["library"], chat=chat["chat"])
        rows = (await call("read", **scope))["messages"]
        assert rows[0]["body"] == rows[1]["body"] == "我叫「姓名01」，电话「电话02」。"
        assert await call("read", **scope, raw=True) == {"state": "denied"}
        rid = (await call("request", **scope, reason="虚构测试"))["request_id"]
        assert (await call("status", request_id=rid, collect=True)) == {"state": "pending"}
        assert len(broker.access.pending()[0]["items"]) == 4
        args = {"request_id": rid, "selection": [1]}
        assert broker.dispatch("ui", None, "decide", args, lambda: True) == {"state": "approved"}
        once = await call("status", request_id=rid, collect=True)
        assert [v["value"] for v in once["fields"]] == ["林星禾"]
        assert await call("status", request_id=rid, collect=True) == {"state": "released"}


def run(model):
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        path = Path(tmp) / "broker.sock"
        vault = Vault(tmp, secrets.token_bytes(32), create=True)
        broker = Broker(vault, model)
        previewed(broker, model)
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(path))
            server.listen(1)

            def handle():
                client, _ = server.accept()
                with client:
                    try:
                        broker.handle(
                            client,
                            dict(
                                roles={str(os.getuid()): "gateway"},
                                agent="local-demo",
                                destination="synthetic-client",
                            ),
                        )
                    except EOFError:
                        pass

            thread = threading.Thread(target=handle, daemon=True)
            thread.start()
            asyncio.run(check(broker, path))
            thread.join(5)
            assert not thread.is_alive()
        vault.close()
    print(
        "PASS: synthetic batch, preview, commit, replay, MCP stdio, simulated approval, one-time release"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    run(parser.parse_args().model)
