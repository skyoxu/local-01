"""Windows path rules and directory handles for Local 01 (ADR-0011)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from contextlib import contextmanager
from pathlib import Path
import stat


class ProjectError(Exception):
    def __init__(self, code: str, message: str, path: Path | None = None, *, details: dict | None = None):
        self.code = code
        self.path = path
        self.details = details
        super().__init__(f"{message} Path: {path}" if path is not None else message)


_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
_DEVICES.update(f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³")
_FORBIDDEN = set('<>:"/\\|?*')
_REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT


def validate_name(name: str) -> None:
    if not isinstance(name, str) or not name or name[-1] in " .":
        raise ProjectError("invalid_name", "Enter a valid Windows project name.")
    if any(char in _FORBIDDEN or ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in name):
        raise ProjectError("invalid_name", "The project name contains a character Windows disallows.")
    if name.split(".", 1)[0].rstrip(" ").upper() in _DEVICES:
        raise ProjectError("invalid_name", "The project name is reserved by Windows.")
    if len(name.encode("utf-16-le")) > 510:
        raise ProjectError("invalid_name", "The project name exceeds 255 UTF-16 units.")


def workspace_path(workspace: os.PathLike[str] | str) -> Path:
    path = Path(os.path.abspath(workspace))
    drive = path.drive
    if len(drive) != 2 or drive[0].upper() not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" or drive[1] != ":":
        raise ProjectError("invalid_workspace", "Choose a local Windows workspace directory.", path)
    for part in path.parts[1:]:
        try:
            validate_name(part)
        except ProjectError as error:
            raise ProjectError("invalid_workspace", "The workspace path contains an invalid component.", path) from error
    return path


def attributes(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if getattr(info, "st_file_attributes", 0) & _REPARSE:
        raise ProjectError("unsafe_path", "Windows reparse points are blocked.", path)
    return info


def plain_file(path: Path, *, single_link: bool = False) -> bool:
    info = attributes(path)
    if info is None:
        return False
    if not stat.S_ISREG(info.st_mode) or (single_link and info.st_nlink != 1):
        raise ProjectError("unsafe_path", "Expected a regular file within the project.", path)
    return True


def _kernel_function(name, result, *arguments):
    function = getattr(ctypes.WinDLL("kernel32", use_last_error=True), name)
    function.restype = result
    function.argtypes = arguments
    return function


@contextmanager
def _pin(path: Path, *, directory: bool, protect_contents: bool = False):
    """Hold a no-delete handle and optionally exclude writers to the verified file."""
    open_handle = _kernel_function(
        "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD,
        wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    close_handle = _kernel_function("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    get_final_name = _kernel_function(
        "GetFinalPathNameByHandleW", wintypes.DWORD, wintypes.HANDLE,
        wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
    )
    share_mode = 1 if protect_contents else 3
    desired_access = 0x80000000 if protect_contents else 0
    open_existing = 3
    flags = 0x02200000 if directory else 0x00200000
    handle = open_handle(str(path), desired_access, share_mode, None, open_existing, flags, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = attributes(path)
        if directory:
            if info is None or not stat.S_ISDIR(info.st_mode):
                raise ProjectError("invalid_directory", "Expected a workspace or project directory.", path)
        elif info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ProjectError("unsafe_path", "Expected a regular file within the project.", path)
        buffer = ctypes.create_unicode_buffer(32768)
        length = get_final_name(handle, buffer, len(buffer), 0)
        if not length or length >= len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        final_path = buffer.value.removeprefix("\\\\?\\")
        yield Path(final_path)
    finally:
        close_handle(handle)


def pin_directory(path: Path):
    return _pin(path, directory=True)


def pin_project_file(path: Path, *, protect_contents: bool = False):
    return _pin(path, directory=False, protect_contents=protect_contents)
