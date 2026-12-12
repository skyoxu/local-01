"""Host-only Access API credential provisioning using Windows Credential Manager (ADR-0035)."""

import ctypes as c
from ctypes import wintypes as w
import json
import os
import re
from pathlib import Path
import tkinter as tk

from ._private_state import _function
from .invitations import Registry
from .invitation_sync import Cloud, SyncError


class Credential(c.Structure):
    _fields_ = [
        ("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
        ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD), ("CredentialBlob", w.LPVOID),
        ("Persist", w.DWORD), ("AttributeCount", w.DWORD), ("Attributes", w.LPVOID),
        ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR),
    ]


def remember(target, token):
    raw = token.encode("ascii")
    buf = c.create_string_buffer(raw)
    item = Credential(Type=1, TargetName=target, CredentialBlobSize=len(raw), Persist=2,
                      CredentialBlob=c.cast(buf, w.LPVOID), UserName="Local01 Access")
    try:
        if not _function("advapi32", "CredWriteW", w.BOOL, c.POINTER(Credential), w.DWORD)(c.byref(item), 0):
            raise SyncError("storage")
    finally:
        c.memset(buf, 0, len(raw))


def recall(target):
    ptr = c.POINTER(Credential)()
    read = _function("advapi32", "CredReadW", w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(type(ptr)))
    if not read(target, 1, 0, c.byref(ptr)):
        raise SyncError("credential")
    try:
        return c.string_at(ptr.contents.CredentialBlob, ptr.contents.CredentialBlobSize).decode("ascii")
    finally:
        _function("advapi32", "CredFree", None, w.LPVOID)(ptr)


def registry():
    directory = Path(os.environ["LOCALAPPDATA"]) / "Local01-Invited"
    return Registry(directory, json.loads((directory / "gateway.json").read_text(encoding="utf-8-sig")))


def target(book):
    return "Local01/Access/" + book.audience


def client(book, token=None):
    try:
        ids = json.loads(book.path.with_name("policy.json").read_text(encoding="utf-8-sig"))
        return Cloud(ids, token if token is not None else recall(target(book)))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SyncError("setup") from exc


def setup():
    book = registry()
    root = tk.Tk()
    root.title("Local 01 · 绑定邀请策略")
    root.geometry("+85+330")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    tk.Label(root, text="绑定邀请管理", font=("Microsoft YaHei", 14, "bold")).pack(pady=(20, 4))
    tk.Label(root, text=book.host).pack()
    message = tk.StringVar(value="粘贴专用用户令牌，或留空以读取并清除剪贴板中的令牌。\n令牌只保存在当前用户的 Windows 凭据管理器。")
    tk.Label(root, textvariable=message, width=70, height=4).pack(padx=14)

    field = tk.Entry(root, show="*", width=48, exportselection=False)
    field.pack(pady=(0, 10))
    field.focus_set()

    def bind():
        try:
            pasted = field.get().strip()
            field.delete(0, "end")
            token = pasted or root.clipboard_get().strip()
            if not re.fullmatch(r"cfut_[A-Za-z0-9_-]{40,100}", token):
                message.set("未识别到 Cloudflare 用户 API 令牌，请粘贴令牌本身。")
                return
            service = client(book, token)
            if not pasted:
                root.clipboard_clear()
            message.set("正在核对应用与专用邮箱策略…")
            root.update_idletasks()
            service.sync(book, check_only=True)
            remember(target(book), token)
        except (tk.TclError, OSError, SyncError, ValueError) as exc:
            reason = exc.args[0] if isinstance(exc, SyncError) else ""
            if isinstance(exc, tk.TclError):
                message.set("Windows 剪贴板不可用，请先在浏览器中复制令牌。")
                return
            if reason == "conflict" and len(exc.args) > 1:
                message.set("未保存，以下检查未通过\n" + exc.args[1])
                return
            message.set({"app_denied": "Cloudflare 拒绝读取应用。请检查令牌的授权和生效时间。",
                         "policy_denied": "Cloudflare 拒绝访问专用策略。请核对策略权限。",
                         "conflict": "策略或应用与配置不符，未保存。", "cloud": "Cloudflare 请求失败，未保存。",
                         "storage": "Windows 凭据管理器无法写入。", "setup": "请检查本机 policy.json。"
                         }.get(reason, "请重新复制有效的专用令牌，核对 Access 应用与策略权限。"))
            return
        message.set("已核对专用策略并保存。请回到邀请管理页面刷新。")
        button.configure(state="disabled")

    button = tk.Button(root, text="验证并保存", command=bind, padx=16, pady=4)
    button.pack(pady=(0, 18))
    root.mainloop()


if __name__ == "__main__":
    setup()
