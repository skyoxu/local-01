"""ADR-0053. One-shot private reader transport. Never forward child diagnostics."""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from threading import BoundedSemaphore, Event, Thread
from time import monotonic


_SLOTS = BoundedSemaphore(3)
SNAPSHOT = "kbs-07b076cddbbd05bd"
CATALOG = "2026.12.0"
QUERY = ("hit", "multiple", "zero_hit")
EXIT = {"hit": 0, "multiple": 0, "zero_hit": 0, "ok": 0, "invalid_request": 2,
        "no_catalog": 3, "snapshot_missing": 3, "id_missing": 4, "version_missing": 4, "unavailable": 4}


class Failure(Exception):
    """Public error code. No raw subprocess or OS errors."""


def require(condition, status="invalid_result"):
    if not condition:
        raise Failure(status)


_WORKBENCH = Path(__file__).absolute().parents[1]
_SIBLING = Path("..") / "local04"


def configure(workspace):
    """ADR-0053. Optional host-only opt-in, never read config from a selected project."""
    if workspace != _WORKBENCH or "LOCAL01_KB_ROOT" in os.environ:
        return
    try:
        config = parse(load(_WORKBENCH, "runtime/kb.local.json", 1024, "invalid_configuration"))
        value = config.get("LOCAL01_KB_ROOT")
        if isinstance(value, str) and Path(value) == _SIBLING:
            os.environ["LOCAL01_KB_ROOT"] = value
    except (Failure, OSError, ValueError, RecursionError):
        # An unavailable local catalog must never prevent the service from starting.
        return


def root(value=None):
    value = os.environ.get("LOCAL01_KB_ROOT") if value is None else value
    require(value, "not_configured")
    path = Path(value)
    if path == _SIBLING:
        # No cwd dependence or link resolution before the component checks below.
        path = _WORKBENCH.parent / _SIBLING.name
    require(path.is_absolute() and not str(path).startswith(("\\\\", "//")), "invalid_configuration")
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        require(stat.S_ISDIR(info.st_mode) and not _linked(info), "invalid_configuration")
    return path


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def load(base, relative, maximum, status):
    path = base
    for part in relative.split("/"):
        path = path / part
        info = path.lstat()
        require(not _linked(info), status)
    require(stat.S_ISREG(info.st_mode) and info.st_size <= maximum, status)
    with path.open("rb") as stream:
        data = stream.read(maximum+1)
    require(len(data) <= maximum, status)
    return data


def safe(action):
    if not _SLOTS.acquire(blocking=False):
        return dict(status="busy")
    try:
        return action()
    except Failure as exc:
        return dict(status=str(exc))
    except PermissionError:
        return dict(status="permission_denied")
    except (NotADirectoryError, FileNotFoundError):
        return dict(status="no_catalog")
    except (OSError, subprocess.SubprocessError):
        return dict(status="reader_error")
    except (ValueError, AttributeError, TypeError, KeyError, RecursionError, OverflowError):
        return dict(status="invalid_result")
    finally:
        _SLOTS.release()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _unique(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs))
    return value


def parse(data):
    try:
        result = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        require(isinstance(result, dict))
        encode(result)
        return result
    except (ValueError, RecursionError, OverflowError) as exc:
        raise Failure("invalid_result") from exc


def check_hits(result, limit):
    candidates = result["candidates"]
    truncated = result.get("truncated", False)
    require(type(truncated) is bool and isinstance(candidates, list) and len(candidates) <= limit)
    require(all(isinstance(row, dict) for row in candidates))
    require(not truncated or len(candidates) == limit)
    status = "multiple" if len(candidates) > 1 or truncated else "hit" if candidates else "zero_hit"
    require(result["status"] == status)
    return candidates


def _drain(stream, maximum, buffer, bad):
    try:
        with stream:
            buffer.extend(stream.read(maximum+1))
        if len(buffer) > maximum:
            bad.set()
    except OSError:
        bad.set()


def _write(stream, payload):
    try:
        with stream:
            stream.write(payload)
    except OSError:
        pass  # Early process exit is handled at the protocol boundary.


def call(directory, args, request, cancel=None, timeout=12):
    require(not cancel or not cancel.is_set(), "cancelled")
    payload = encode(request)
    require(len(payload) <= 256*1024, "invalid_request")
    # Direct interpreter avoids an extra Windows venv launcher surviving cancellation.
    executable = Path(getattr(sys, "_base_executable", None) or sys.executable)
    if executable.name.lower() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    argv = [str(executable), "-I", "-S", "-B", "-X", "utf8", *args]
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    stdout, stderr, bad = bytearray(), bytearray(), Event()
    with subprocess.Popen(argv, cwd=directory, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        threads = [Thread(target=_drain, args=(proc.stdout, 4*1024*1024, stdout, bad)),
                   Thread(target=_drain, args=(proc.stderr, 65536, stderr, bad)),
                   Thread(target=_write, args=(proc.stdin, payload))]
        deadline = monotonic()+timeout
        try:
            for thread in threads:
                thread.start()
            while proc.poll() is None:
                require(not bad.is_set())
                require(not cancel or not cancel.is_set(), "cancelled")
                require(monotonic() < deadline, "timeout")
                try:
                    proc.wait(timeout=0.03)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            for thread in threads:
                if thread.ident is not None:
                    thread.join()
        require(not cancel or not cancel.is_set(), "cancelled")
        require(not bad.is_set())
        require(proc.returncode not in (1, 5) and not stderr, "reader_error")
        return parse(stdout), proc.returncode
