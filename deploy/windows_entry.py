"""Packaged synthetic desktop. Never accept chat text, user files or keys."""

from pathlib import Path
import sys
import tempfile

from chatveil.windows import main, profile
from chatveil.worker import FILES, main as model_main
from chatveil.win_identity import server
from experiments.weights import prepare


def smoke(model):
    import tkinter as tk
    from chatveil.vault import require
    from chatveil.gateway import tools
    from chatveil.win_fixture import TEXTS, KEYWORDS
    from chatveil.categories import ALL
    from chatveil.service import Broker
    from chatveil.settings import FilterDialog
    from win32com.shell import shell, shellcon

    require(shell.SHGetFolderPath(0, shellcon.CSIDL_LOCAL_APPDATA, None, 0))
    require(len(tools()) == 4)
    require(server().rp.id == "chatveil.localhost")
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "self-test"
        vault = profile(home)
        # No unattended grant. Check the fixed model output in an isolated database.
        from chatveil.recognition import recognize

        spans = recognize(list(TEXTS), model, KEYWORDS)
        require(len(spans) == len(TEXTS) and all(spans))
        require({s.kind for row in spans for s in row} == ALL)
        root = tk.Tk()
        root.withdraw()
        chooser = FilterDialog(root, Broker(vault, model))
        require(chooser.selected() == ALL)
        chooser.choose(ALL - {"链接"})
        require("链接" not in chooser.selected())
        root.update_idletasks()
        root.destroy()
        library = vault.library
        vault.close()
        reopened = profile(home)
        require(reopened.library == library)
        reopened.close()
    print("Windows package: Tk, model subprocess, DPAPI, SQLite, MCP and WebAuthn imports OK")


def launch():
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture-worker":
        sys.argv.pop(1)
        model_main()
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        smoke(Path(sys.argv[2]))
        return
    if len(sys.argv) == 1:
        from tkinter import Tk, messagebox
        from win32com.shell import shell, shellcon

        model = (
            Path(shell.SHGetFolderPath(0, shellcon.CSIDL_LOCAL_APPDATA, None, 0))
            / "ChatVeil-Models"
            / "privacy-filter"
        )
        if not all((model / name).is_file() for name in FILES):
            root = Tk()
            root.withdraw()
            ok = messagebox.askyesno(
                "ChatVeil · 首次使用",
                "演示只处理内置虚构消息。是否从 Hugging Face 下载约 945 MB 的 OpenAI Privacy Filter 官方模型？\n\n下载时请保留控制台窗口。",
            )
            if not ok:
                root.destroy()
                return
            try:
                print("Downloading verified model files. Please keep this window open.", flush=True)
                prepare(model)
            except (Exception, SystemExit):
                messagebox.showerror(
                    "下载未完成", "请检查网络、可用空间和文件完整性。模型未就绪，不会启动识别。"
                )
                raise SystemExit(1) from None
            finally:
                root.destroy()
        sys.argv.extend(["--model", str(model)])
    main()


if __name__ == "__main__":
    launch()
