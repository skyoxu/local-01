"""Open the loopback-only invitation page in its dedicated interpreter (ADR-0035)."""

from pathlib import Path
import subprocess
import ctypes

root = Path(__file__).resolve().parent
python = root / "logs/local01/remote/venv/Scripts/pythonw.exe"
try:
    subprocess.Popen([str(python), "-B", "-m", "workbench.invitation_page"], cwd=root)
except OSError:
    ctypes.windll.user32.MessageBoxW(None, "请先安装本机邀请管理运行环境。", "Local 01", 16)
