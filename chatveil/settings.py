"""Local-only category chooser. No setting changes on window close or Cancel."""

import tkinter as tk
from tkinter import ttk, messagebox

from .categories import LABELS, ALL
from .filtering import apply_local

EXAMPLES = {
    "姓名": "真实姓名、昵称、称呼",
    "电话": "手机、座机、尾号",
    "身份证": "身份证号码",
    "邮箱": "电子邮箱地址",
    "链接": "网页、域名、分享链接",
    "地址": "住址、收货地址",
    "日期": "生日、出生日期",
    "秘密": "口令、验证码、取件码",
    "账号": "微信号、银行卡号",
    "财务": "工资、存款、负债",
    "健康": "疾病、诊断、用药",
    "身份": "学校、工作单位、班级",
    "位置": "实时位置、出行计划",
    "商业秘密": "内部项目、未公开合同",
    "自定义": "本机示例词「雾蓝风筝」",
    "敏感": "分类不确定的片段",
}


class FilterDialog:
    def __init__(self, parent, broker):
        self.broker = broker
        self.initial = broker.vault.enabled
        win = self.window = tk.Toplevel(parent)
        win.title("ChatVeil · 过滤设置")
        win.transient(parent)
        win.resizable(True, True)
        wrap = ttk.Frame(win, padding=16)
        wrap.pack(fill="both", expand=True)
        footer = ttk.Frame(wrap)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(footer, text="保存设置", command=self.save).pack(side="right")
        ttk.Button(footer, text="取消", command=win.destroy).pack(side="right", padx=8)
        self.summary = ttk.Label(footer)
        self.summary.pack(side="left")
        ttk.Label(wrap, text="勾选要隐藏的类型", font=("Microsoft YaHei UI", 13, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            wrap,
            text="取消勾选后，原文会出现在本地结果和 MCP 读取结果中，无需逐次审批。",
            foreground="#9c3700",
            wraplength=710,
        ).pack(anchor="w", pady=(4, 10))
        buttons = ttk.Frame(wrap)
        buttons.pack(fill="x")
        for label, choice in [
            ("全部开启", ALL),
            ("全部关闭", set()),
            ("恢复上次保存", self.initial),
        ]:
            ttk.Button(buttons, text=label, command=lambda c=choice: self.choose(c)).pack(
                side="left", padx=(0, 8)
            )
        grid = ttk.Frame(wrap, padding=(0, 8))
        grid.pack(fill="x")
        self.flags = {}
        for i, (kind, label) in enumerate(LABELS.items()):
            flag = tk.BooleanVar(win, value=kind in self.initial)
            self.flags[kind] = flag
            row, col = divmod(i, 2)
            ttk.Checkbutton(grid, text=label, variable=flag, command=self.refresh).grid(
                row=row, column=col * 2, sticky="w", pady=3
            )
            ttk.Label(grid, text=EXAMPLES[kind], foreground="#535d6b").grid(
                row=row, column=col * 2 + 1, padx=(6, 16), sticky="w"
            )
        grid.columnconfigure((1, 3), weight=1)
        ttk.Label(wrap, text="保存后效果预览  ·  重叠命中时，只要有一类开启，整段仍隐藏。").pack(
            anchor="w", pady=(2, 5)
        )
        frame = ttk.Frame(wrap)
        frame.pack(fill="both", expand=True)
        self.preview = tk.Text(frame, height=6, width=82, wrap="word", exportselection=False)
        scroll = ttk.Scrollbar(frame, command=self.preview.yview)
        scroll.pack(side="right", fill="y")
        self.preview.configure(yscrollcommand=scroll.set)
        self.preview.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda event: win.destroy())
        self.refresh()
        win.grab_set()

    def choose(self, selected):
        for kind, flag in self.flags.items():
            flag.set(kind in selected)
        self.refresh()

    def selected(self):
        return frozenset(kind for kind, flag in self.flags.items() if flag.get())

    def refresh(self):
        selected = self.selected()
        self.summary.configure(text=f"已开启 {len(selected)} / {len(ALL)} 类")
        values = self.broker.vault.local_preview(selected)
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert(
            "end",
            "\n".join(values)
            or "确认保存虚构消息后，可在这里预览不同设置的效果。入库复核显示完整脱敏的存储版本。",
        )
        self.preview.configure(state="disabled")

    def save(self):
        selected = self.selected()
        newly_visible = self.initial - selected
        if newly_visible:
            labels = "、".join(v for k, v in LABELS.items() if k in newly_visible)
            if not messagebox.askyesno(
                "确认显示原文",
                f"即将关闭以下类型的过滤\n\n{labels}\n\n已有及今后的虚构消息都受影响。MCP 读取方可以直接看到相应原文。重新开启无法撤回已发出的内容。确定保存吗？",
                parent=self.window,
                default="no",
            ):
                return
        try:
            apply_local(self.broker, selected)
        except Exception:
            messagebox.showerror(
                "设置未保存", "本地保存失败。请关闭程序并检查数据库权限。", parent=self.window
            )
            return
        self.window.destroy()
