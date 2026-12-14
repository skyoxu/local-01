"""Private Windows launch paths shared by both desktop entry points (ADR-0035)."""

import ctypes
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / "runtime/venv/Scripts/pythonw.exe"
CONNECTOR = ROOT / "runtime/cloudflared/cloudflared-windows-amd64.exe"
DEADLINE = ROOT / "config/cloudflare-until.json"


def error(message):
    ctypes.windll.user32.MessageBoxW(None, message, "Local 01", 16)


def launch(module):
    if module not in ("workbench.owner_access", "workbench.invitation_page"):
        raise ValueError("Unknown desktop launcher.")
    if module == "workbench.owner_access" and not CONNECTOR.is_file():
        error("未找到 Cloudflare 连接器，请检查 runtime\\cloudflared。")
        return
    try:
        subprocess.Popen([str(PYTHON), "-B", "-m", module], cwd=ROOT)
    except OSError:
        error("无法启动专用 Python 环境，请检查 runtime\\venv。")
