"""Local 01 desktop installer. ADR-0031/34/35. No remote installation endpoint."""

import ctypes
import os
from queue import Empty, Queue
import sys
from threading import Thread

sys.dont_write_bytecode = True
TITLE = "Local 01 · 安装工作台"


def notice(message, retry=False):
    flags = (0x05 if retry else 0x00) | 0x10
    return ctypes.windll.user32.MessageBoxW(None, message, TITLE, flags) == 4


def with_progress(install):
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        install(lambda *_: None)
        return
    window = tk.Tk()
    window.title(TITLE)
    window.configure(background="#ffffff")
    window.resizable(False, False)
    window.protocol("WM_DELETE_WINDOW", lambda: None)
    panel = tk.Frame(window, bg="#ffffff", padx=26, pady=22)
    panel.pack()
    status = tk.StringVar(value="正在检查本机工具…")
    tk.Label(panel, text="准备 Local 01 工作台", font=("Microsoft YaHei UI", 14, "bold"),
             bg="#ffffff", fg="#182c26").pack(anchor="w")
    tk.Label(panel, textvariable=status, font=("Microsoft YaHei UI", 10),
             bg="#ffffff", fg="#36443f").pack(anchor="w", pady=(14, 8))
    bar = ttk.Progressbar(panel, length=400, maximum=100)
    bar.pack(fill="x")
    tk.Label(panel, text="首次安装可能需要从 GitHub 下载约 105 MB。", font=("Microsoft YaHei UI", 9),
             bg="#ffffff", fg="#57685e").pack(anchor="w", pady=(10, 0))
    window.update_idletasks()
    x = (window.winfo_screenwidth() - window.winfo_width()) // 2
    y = (window.winfo_screenheight() - window.winfo_height()) // 2
    window.geometry(f"+{max(0, x)}+{max(0, y)}")
    events = Queue()
    errors = []

    def work():
        try:
            install(lambda message, percent: events.put((message, percent)))
        except Exception as error:
            errors.append(error)
        finally:
            events.put(None)

    def tick():
        try:
            while True:
                item = events.get_nowait()
                if item is None:
                    window.destroy()
                    return
                status.set(item[0])
                bar["value"] = item[1]
        except Empty:
            window.after(70, tick)

    Thread(target=work).start()
    window.after(40, tick)
    window.mainloop()
    if errors:
        raise errors[0]


def main():
    if os.name != "nt":
        return 1
    if sys.version_info < (3, 12) or sys.maxsize < 2**32:
        notice("请安装 64 位 Python 3.12，并用它打开本程序。")
        return 1
    try:
        from workbench.install_tools import SetupError, install
        from workbench.launcher import main as launch
    except Exception:
        notice("无法载入工作台。请完整解压仓库，在含 workbench 文件夹的根目录运行本程序。")
        return 1
    while True:
        try:
            with_progress(install)
        except Exception as error:
            message = str(error) if isinstance(error, SetupError) else "安装未完成，请检查本机 Python、磁盘空间和目录权限。"
            if notice(message, retry=True):
                continue
            return 1
        return launch()


if __name__ == "__main__":
    raise SystemExit(main())
