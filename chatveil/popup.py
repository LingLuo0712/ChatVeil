"""Trusted local UI. The separate broker checks the OS identity and polkit."""

import json
import sys
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from .channel import Channel


class Panel:
    def __init__(self, root, channel):
        self.root, self.channel = root, channel
        self.active = None
        self.paused = False
        root.title("ChatVeil · 本地审批")
        root.geometry("800x620")
        bar = ttk.Frame(root, padding=12)
        bar.pack(fill="x")
        self.info = ttk.Label(bar, text="正在连接本地服务")
        self.info.pack(side="left")
        self.toggle = ttk.Button(bar, text="暂停", command=self.pause)
        self.toggle.pack(side="right")
        self.body = ttk.Frame(root, padding=12)
        self.body.pack(fill="both", expand=True)
        self.poll()

    def pause(self):
        self.channel.call("pause", paused=not self.paused)
        self.clear()

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.active = None

    def poll(self):
        try:
            reply = self.channel.call("pending")
            self.paused = reply["paused"]
            self.toggle.configure(text="恢复" if self.paused else "暂停")
            pending = reply["requests"]
            preview = reply.get("preview")
            key = None
            if not self.paused:
                key = pending[0]["request_id"] if pending else (preview or {}).get("batch")
            self.info.configure(
                text="服务暂停"
                if self.paused
                else f"待审批 {len(pending)} 项  ·  当前剩余 {pending[0]['expires_in']} 秒"
                if pending
                else "请检查本批脱敏结果"
                if preview
                else "等待本机申请"
            )
            if key != self.active:
                self.clear()
                self.active = key
                if key:
                    self.root.deiconify()
                    self.root.lift()
                    if pending:
                        self.approval(pending[0])
                    else:
                        self.preview(preview)
        except Exception:
            self.clear()
            self.info.configure(text="连接不可用，未授权。请重启本地审批程序。")
            self.toggle.configure(state="disabled")
            return
        self.root.after(1000, self.poll)

    def preview(self, data):
        ttk.Label(
            self.body, text="入库复核显示完整脱敏的存储版本。读取时按过滤设置显示。发现漏检请拒绝整批。"
        ).pack()
        text = tk.Text(self.body, wrap="word", exportselection=False)
        text.pack(fill="both", expand=True)
        for i, row in enumerate(data["masked"], 1):
            text.insert("end", f"{i}. {json.dumps(row, ensure_ascii=False)}\n")
        text.configure(state="disabled")

        def decide(allow):
            self.channel.call("review", batch=data["batch"], allow=allow)
            self.clear()

        ttk.Button(self.body, text="拒绝整批", command=lambda: decide(False)).pack(side="left")
        ttk.Button(self.body, text="确认脱敏结果并保存", command=lambda: decide(True)).pack(
            side="right"
        )

    def approval(self, data):
        rid = data["request_id"]
        head = (
            f"申请者 {data['agent']}    接收方 {data['destination']}\n"
            f"会话 {data['chat']}\n请求 {rid}\n"
            f"对方填写的理由（不可信）  {data['reason']}"
        )
        ttk.Label(self.body, text=head, wraplength=730, justify="left").pack(anchor="w")
        ttk.Label(
            self.body,
            text="仅勾选需要释放的字段。接收方能推断其他同号记录，原值发出后无法保证撤回。",
        ).pack(pady=8)
        box = ttk.Frame(self.body)
        box.pack(fill="both", expand=True)
        canvas = tk.Canvas(box, highlightthickness=0)
        scroll = ttk.Scrollbar(box, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        rows = ttk.Frame(canvas)
        canvas.create_window(0, 0, anchor="nw", window=rows)
        rows.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        self.selected = {}
        summary = ttk.Label(self.body, wraplength=700)
        summary.pack(anchor="w", pady=6)

        def update():
            checked = [item for item in data["items"] if self.selected[item["occurrence"]].get()]
            nums = sorted(set(item["number"] for item in checked))
            summary.configure(
                text=f"已选 {len(checked)} / {len(data['items'])} 处，共 {len(nums)} 个编号"
            )
            self.approve.configure(state="normal" if checked else "disabled")

        for item in data["items"]:
            flag = tk.BooleanVar(value=False)
            self.selected[item["occurrence"]] = flag
            stamp = datetime.fromtimestamp(item["at"]).strftime("%Y-%m-%d %H:%M:%S")
            label = f"{stamp}    消息 {item['seq']}    第 {item['slot'] + 1} 处    {item['kind']}{item['number']:02}"
            ttk.Checkbutton(rows, text=label, variable=flag, command=update).pack(anchor="w")

        def decide(allow):
            selected = [i for i, v in self.selected.items() if v.get()] if allow else []
            if allow:
                numbers = sorted(
                    {item["number"] for item in data["items"] if item["occurrence"] in selected}
                )
                if not selected or not messagebox.askyesno(
                    "确认单次授权",
                    f"向 {data['destination']} 释放 {len(selected)} 处\n编号 {numbers}",
                    default="no",
                ):
                    return
            response = self.channel.call("decide", request_id=rid, selection=selected)
            self.clear()
            if allow and response.get("state") != "approved":
                messagebox.showwarning("未授权", "身份验证未通过或申请已过期。")

        def choose(value):
            for v in self.selected.values():
                v.set(value)
            update()

        for label, command in [
            ("拒绝", lambda: decide(False)),
            ("全选本次", lambda: choose(True)),
            ("清空", lambda: choose(False)),
        ]:
            ttk.Button(self.body, text=label, command=command).pack(side="left")
        self.approve = ttk.Button(
            self.body, text="验证身份并授权一次", command=lambda: decide(True)
        )
        self.approve.pack(side="right")
        update()


if __name__ == "__main__":
    root = tk.Tk()
    root.report_callback_exception = lambda *_: root.destroy()
    Panel(root, Channel(sys.argv[1]))
    root.mainloop()
