"""Create and verify private Windows storage for loopback credentials (AD-2)."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import os
from pathlib import Path

from .paths import ProjectError, attributes, pin_directory
from .projects import ProjectIndex


def _function(library, name, result, *arguments):
    function = getattr(ctypes.WinDLL(library, use_last_error=True), name)
    function.restype = result
    function.argtypes = arguments
    return function


def _checked(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())


def _free(pointer):
    _function("kernel32", "LocalFree", wintypes.HLOCAL, wintypes.HLOCAL)(pointer)


def _user_sid() -> str:
    open_token = _function(
        "advapi32", "OpenProcessToken", wintypes.BOOL, wintypes.HANDLE,
        wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
    )
    get_information = _function(
        "advapi32", "GetTokenInformation", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    )
    sid_to_string = _function(
        "advapi32", "ConvertSidToStringSidW", wintypes.BOOL,
        wintypes.LPVOID, ctypes.POINTER(wintypes.LPWSTR),
    )
    close_handle = _function("kernel32", "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    token = wintypes.HANDLE()
    _checked(open_token(wintypes.HANDLE(-1), 8, ctypes.byref(token)))
    try:
        size = wintypes.DWORD()
        get_information(token, 1, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        _checked(get_information(token, 1, buffer, size, ctypes.byref(size)))
        sid = ctypes.cast(buffer, ctypes.POINTER(wintypes.LPVOID)).contents
        text = wintypes.LPWSTR()
        _checked(sid_to_string(sid, ctypes.byref(text)))
        try:
            return text.value
        finally:
            _free(text)
    finally:
        close_handle(token)


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.DWORD),
        ("descriptor", wintypes.LPVOID),
        ("inherit_handle", wintypes.BOOL),
    ]


_OWNER_AND_DACL = 0x05


def _descriptor_text(descriptor) -> str:
    to_string = _function(
        "advapi32", "ConvertSecurityDescriptorToStringSecurityDescriptorW", wintypes.BOOL,
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(wintypes.DWORD),
    )
    text = wintypes.LPWSTR()
    _checked(to_string(descriptor, 1, _OWNER_AND_DACL, ctypes.byref(text), None))
    try:
        return text.value
    finally:
        _free(text)


def _current_directory_descriptor(path: Path) -> str:
    get_security = _function(
        "advapi32", "GetNamedSecurityInfoW", wintypes.DWORD, wintypes.LPWSTR,
        wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID,
        wintypes.LPVOID, ctypes.POINTER(wintypes.LPVOID),
    )
    descriptor = wintypes.LPVOID()
    result = get_security(str(path), 1, _OWNER_AND_DACL, None, None, None, None, ctypes.byref(descriptor))
    if result:
        raise ctypes.WinError(result)
    try:
        return _descriptor_text(descriptor)
    finally:
        _free(descriptor)


def instance_directory() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise ProjectError("service_setup", "Set LOCALAPPDATA to your Windows local application data directory.")
    root = ProjectIndex(base).canonical_workspace() / "Local01-Workbench"
    from_string = _function(
        "advapi32", "ConvertStringSecurityDescriptorToSecurityDescriptorW", wintypes.BOOL,
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.DWORD),
    )
    create_directory = _function(
        "kernel32", "CreateDirectoryW", wintypes.BOOL,
        wintypes.LPCWSTR, ctypes.POINTER(_SecurityAttributes),
    )
    descriptor = wintypes.LPVOID()
    try:
        sid = _user_sid()
        sddl = f"O:{sid}D:P(A;OICI;FA;;;{sid})"
        _checked(from_string(sddl, 1, ctypes.byref(descriptor), None))
        security = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, False)
        created = create_directory(str(root), ctypes.byref(security))
        if not created and ctypes.get_last_error() != 183:
            raise ctypes.WinError(ctypes.get_last_error())
        attributes(root)
        if not root.is_dir() or _current_directory_descriptor(root) != _descriptor_text(descriptor):
            raise ProjectError("service_setup", "The instance directory is not private to this Windows user.", root)
        return root
    except OSError as error:
        raise ProjectError(
            "service_setup", "Check access to the Windows instance directory and retry.", root,
        ) from error
    finally:
        _free(descriptor)


@contextmanager
def task_directory(root: Path, path: Path, *, create: bool):
    """Keep native work outside project ancestry and pin the controlled private path."""
    if path.parent != root / "tasks":
        raise ProjectError("unsafe_path", "The native task directory is outside private storage.")
    with pin_directory(root) as pinned_root:
        tasks = pinned_root / "tasks"
        if create:
            tasks.mkdir(exist_ok=True)
        with pin_directory(tasks) as pinned_tasks:
            task = pinned_tasks / path.name
            if create:
                task.mkdir(exist_ok=True)
            with pin_directory(task) as pinned_task:
                yield pinned_task
