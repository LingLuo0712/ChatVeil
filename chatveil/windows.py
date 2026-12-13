"""Native Windows preview. Only the fixed, synthetic batch can enter the model."""

import argparse
import asyncio
import logging
import os
from pathlib import Path
import queue
import secrets
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from .popup import Panel
from .service import Broker
from .vault import Message, Peer, require
from .filtering import PreviewVault
from .settings import FilterDialog
from .categories import ALL
from .win_fixture import TEXTS, KEYWORDS
from .win_identity import check_private, enroll, protected_key, verify


def profile(home):
    new = not home.exists()
    if new:
        home.mkdir(mode=0o700)
    check_private(home, initialize=new)
    keyfile = home / "master.dpapi"
    if not new:
        check_private(keyfile)
    key = protected_key(keyfile, create=new)
    return PreviewVault(home, key, create=new)


def ingest_fixture(broker):
    messages = [
        Message(
            "synthetic",
            str(i),
            1797120000 + i,
            text,
            {(2, 5): "persona-one"} if i in (0, 2) else {},
        )
        for i, text in enumerate(TEXTS)
    ]
    return broker.vault.ingest(messages, broker.model, KEYWORDS, review=broker.preview)


class Gateway:
    """The stdio adapter has no role, authentication or enrollment arguments."""

    def __init__(self, broker, mcp):
        self.broker = broker
        name = "本机 MCP 测试进程" if mcp else "本机虚构演示"
        self.peer = Peer(name, name, secrets.token_hex(16))

    def call(self, action, **kwargs):
        require(action in ("query", "read", "request", "status"))
        return self.broker.dispatch("gateway", self.peer, action, kwargs, None)


class LocalUI:
    def __init__(self, broker, credential, root):
        self.broker = broker
        self.credential = credential
        self.root = root

    def call(self, action, **kwargs):
        def confirm():
            check_private(self.credential)
            return verify(
                self.root.winfo_id(),
                self.credential,
                self.broker.vault.library,
                kwargs["request_id"],
                kwargs["selection"],
            )

        try:
            return self.broker.dispatch("ui", None, action, kwargs, confirm)
        except Exception:
            if action == "decide":
                return {"state": "denied"}
            raise


class Desktop:
    def __init__(self, root, broker, home, mcp):
        self.root = root
        self.broker = broker
        self.mcp = mcp
        self.gateway = Gateway(broker, mcp)
        self.credential = home / "verifier.bin"
        self.events = queue.Queue()
        self.local_request = None
        top = ttk.Frame(root, padding=(12, 10))
        top.pack(fill="x")
        self.status = ttk.Label(
            top, text="只处理内置虚构样本。正在检查本地库和模型…", wraplength=740
        )
        self.status.pack(anchor="w", pady=6)
        self.filters = ttk.Button(top, command=self.settings)
        self.filters.pack(side="left", padx=(0, 6))
        self.update_filters()
        self.show = ttk.Button(top, text="查看脱敏结果", state="disabled", command=self.show_rows)
        self.show.pack(side="left")
        self.register = ttk.Button(top, text="注册 Windows 验证", command=self.register_local)
        self.register.pack(side="left", padx=6)
        if self.credential.exists():
            self.register.configure(text="已注册系统验证", state="disabled")
        self.ask = ttk.Button(top, text="模拟解密申请", state="disabled", command=self.request)
        if not mcp:
            self.ask.pack(side="left")
        self.panel = Panel(root, LocalUI(broker, self.credential, root))
        root.title("ChatVeil · Windows 虚构数据测试")
        root.geometry("820x720")
        root.protocol("WM_DELETE_WINDOW", self.stop)
        root.after(200, self.poll)
        threading.Thread(target=self.load, daemon=True).start()
        if mcp:
            threading.Thread(target=self.serve, daemon=True).start()

    def load(self):
        try:
            ingest_fixture(self.broker)
            self.events.put("ready")
        except Exception:
            self.events.put("failed")

    def serve(self):
        from .gateway import run

        try:
            asyncio.run(run(self.gateway))
        finally:
            self.events.put("stop")

    def poll(self):
        while not self.events.empty():
            event = self.events.get_nowait()
            if event == "stop":
                self.stop()
                return
            if event == "ready":
                self.status.configure(
                    text=f"{len(TEXTS)} 条虚构消息已入库。可调整过滤类型，查看效果或测试授权。"
                )
                self.show.configure(state="normal")
                self.ask.configure(state="normal")
            elif event == "failed":
                self.status.configure(text="本批未保存。请检查模型与依赖，或在拒绝、超时后重启。")
        if self.local_request and not self.broker.access.paused:
            try:
                reply = self.gateway.call("status", request_id=self.local_request, collect=True)
            except Exception:
                reply = {"state": "denied"}
            if reply["state"] not in ("pending", "approved"):
                self.local_request = None
                self.ask.configure(state="normal")
                if reply.get("fields"):
                    text = "\n".join(
                        f"「{v['kind']}{v['number']:02}」  {v['value']}" for v in reply["fields"]
                    )
                    messagebox.showinfo("仅本机显示 · 已领取一次", text)
                else:
                    self.status.configure(text="本次未释放原值。可重新提交虚构申请。")
        self.root.after(300, self.poll)

    def scope(self):
        info = self.gateway.call("query")
        return {"library": info["library"], "chat": info["chats"][0]["chat"]}

    def update_filters(self):
        count = len(self.broker.vault.enabled)
        self.filters.configure(text=f"过滤设置  {count}/{len(ALL)}")
        self.ask_state = count > 0

    def settings(self):
        dialog = FilterDialog(self.root, self.broker)
        self.root.wait_window(dialog.window)
        self.update_filters()
        if self.panel.active and not self.broker.review.pending():
            self.panel.clear()

    def show_rows(self):
        if self.broker.access.paused:
            return
        rows = self.gateway.call("read", **self.scope())["messages"]
        messagebox.showinfo("已提交的脱敏文字", "\n\n".join(r["body"] for r in rows))

    def register_local(self):
        if not messagebox.askyesno(
            "注册本地通行密钥",
            "是否用 Windows 为 chatveil.localhost 创建测试凭据？仅供本机审批。取消不影响脱敏演示。",
            default="no",
        ):
            return
        try:
            enroll(self.root.winfo_id(), self.credential)
            self.register.configure(text="已注册系统验证", state="disabled")
        except Exception:
            messagebox.showwarning("未完成注册", "系统不支持、已取消或凭据不可用。不会释放原值。")

    def request(self):
        if self.broker.access.paused or self.local_request:
            return
        if not self.ask_state or not any(
            r["fields"] for r in self.gateway.call("read", **self.scope())["messages"]
        ):
            messagebox.showinfo("无待解密字段", "本次没有被过滤的字段。可在过滤设置中重新开启。")
            return
        result = self.gateway.call(
            "request", **self.scope(), reason="检查虚构字段能否按选择单独恢复"
        )
        self.local_request = result["request_id"]
        self.ask.configure(state="disabled")

    def stop(self):
        self.broker.access.pause(True)
        self.broker.review.cancel()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--mcp", action="store_true", help="local synthetic stdio host only")
    args = parser.parse_args()
    if os.name != "nt":
        raise SystemExit("Windows only")
    logging.disable(logging.CRITICAL)
    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda *_: root.destroy()
    try:
        from win32com.shell import shell, shellcon

        home = (
            Path(shell.SHGetFolderPath(0, shellcon.CSIDL_LOCAL_APPDATA, None, 0))
            / "ChatVeil-Synthetic-v3"
        )
        vault = profile(home)
        Desktop(root, Broker(vault, args.model.resolve()), home, args.mcp)
        root.deiconify()
        root.mainloop()
    except Exception:
        messagebox.showerror(
            "ChatVeil", "无法打开本地测试库。请检查当前账户、目录权限和依赖。原文件不会被覆盖。"
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
