"""Time-limited owner access to a running Local 01 workbench on Windows (ADR-0035)."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Event, Thread
import time
import tkinter as tk

from waitress import create_server

from .instance import DEFAULT_WORKSPACE, LOOPBACK, Workspace
from .invited import PORT
from .invitations import GuestAccess, Registry, save
from .remote_runtime import CONNECTOR, DEADLINE, error
from .paths import ProjectError
from .shared import DesktopGateway


HOURS = 72
MAX_EXTENSION_HOURS = 120
CONNECT_TIMEOUT = 90
TOOL_HASH = "d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba"
BEIJING = dt.timezone(dt.timedelta(hours=8))


# One owner-approved lease only. Its original expiry and prior extension must both match.
_JAN_WINDOW = {"original": 1797335524, "until": 1797767524,
               "owner_until": int(dt.datetime(2027, 1, 1, 23, 59, 59, tzinfo=BEIJING).timestamp())}


def extend_deadline(path, original, hours):
    """Record a single owner-approved extension against an exact saved deadline."""
    saved = json.loads(path.read_text(encoding="utf-8"))
    if (type(saved) is not int or type(original) is not int or saved != original or original <= 0
            or type(hours) is not int or not 1 <= hours <= MAX_EXTENSION_HOURS):
        raise ValueError("Invalid extension or changed share deadline.")
    until = original + hours * 3600
    now = time.time()
    if original > now + HOURS * 3600 or until <= now:
        raise ValueError("Extension outside the permitted window.")
    save(path, {"original": original, "until": until})
    return until


def resume_deadline(path, requested=None):
    """A desktop restart cannot extend an existing sharing window."""
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return requested
    original = previous
    if previous == _JAN_WINDOW and all(type(v) is int for v in previous.values()):
        original, previous = previous["original"], previous["owner_until"]
    elif isinstance(previous, dict):
        if set(previous) != {"original", "until"}:
            raise ValueError("Invalid share extension.")
        original, previous = previous["original"], previous["until"]
        if (type(original) is not int or type(previous) is not int
                or not 0 < previous - original <= MAX_EXTENSION_HOURS * 3600):
            raise ValueError("Invalid share extension.")
    if type(original) is not int or original <= 0:
        raise ValueError("Invalid share deadline.")
    now = time.time()
    if original > now + HOURS * 3600:
        raise ValueError("Share deadline outside the permitted window.")
    if previous <= now:
        return requested
    return min(previous, requested) if requested is not None else previous


class Lease:
    """Start once on a successful tunnel connection, fail closed on either clock."""

    def __init__(self, deadline=None, path=None):
        self.path = path
        self.deadline = deadline
        self.end = self.elapsed_end = None
        self.closed = False

    def connected(self):
        if self.end is None and not self.closed:
            now = time.time()
            end = now + HOURS * 3600
            if self.deadline is not None:
                end = min(end, self.deadline)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                saved = resume_deadline(self.path)
                if saved is None:
                    end = int(end)
                else:
                    end = saved if self.deadline is None else min(saved, self.deadline)
                if saved != end:
                    save(self.path, end)
            self.elapsed_end = time.monotonic() + (end - now)
            self.end = end

    def active(self):
        return (not self.closed and self.end is not None and self.elapsed_end is not None
                and time.time() < self.end and time.monotonic() < self.elapsed_end)


def connector_token(value, tunnel_id):
    match = re.fullmatch(r"(?:cloudflared(?:\.exe)?\s+service\s+install\s+)?([A-Za-z0-9+/=_-]{100,1600})",
                         value.strip())
    if match and json.loads(base64.b64decode(match[1] + "==="))["t"] == tunnel_id:
        return match[1]
    raise ValueError("Expected the dedicated tunnel.")


def observe(pipe, connected):
    # Drain without saving or echoing any process output.
    with pipe:
        for line in pipe:
            if b"Registered tunnel connection" in line:
                connected.set()


class OwnerWindow:
    def __init__(self, root, config, directory, deadline=None):
        self.root = root
        self.directory = directory
        self.tunnel_id = config["tunnel_id"]
        self.tool = CONNECTOR
        self.lease = Lease(deadline, DEADLINE)
        self.connected = Event()
        self.process = self.server = None
        self.registry = Registry(directory, config)
        self.gateway = DesktopGateway(GuestAccess(config, self.registry), Workspace.select(DEFAULT_WORKSPACE),
                                      self.lease.active)
        self.gateway.lease = self.lease
        root.title("Local 01 - Owner access")
        root.geometry("510x268")
        self.status = tk.StringVar(value="Offline. Verified running desktop.")
        tk.Label(root, text="Local 01  /  Shared desktop", font=("Segoe UI", 14)).pack(pady=8)
        tk.Label(root, text="All existing projects and model usage. Email OTP only.").pack()
        label = "Use copied tunnel command - share for 72 hours"
        if deadline is not None:
            end = dt.datetime.fromtimestamp(deadline, BEIJING)
            label = f"Resume until {end:%Y-%m-%d %H:%M:%S} Beijing"
        tk.Label(root, text="Optional: paste the dedicated tunnel command here if clipboard access is isolated.").pack()
        self.secret = tk.Entry(root, show="*", width=62, exportselection=False)
        self.secret.pack(pady=3)
        self.start_button = tk.Button(root, text=label, command=self.start)
        self.start_button.pack(pady=6)
        tk.Label(root, textvariable=self.status).pack(pady=4)
        tk.Button(root, text="Stop sharing and close", command=root.destroy).pack(pady=5)
        root.protocol("WM_DELETE_WINDOW", root.destroy)

    def start(self):
        if self.process or self.server:
            return
        if self.lease.deadline is not None and time.time() >= self.lease.deadline:
            self.status.set("Sharing window expired. Close and reopen to start a new window.")
            return
        try:
            pasted = self.secret.get().strip()
            self.secret.delete(0, "end")
            token = connector_token(pasted or self.root.clipboard_get(), self.tunnel_id)
            if not pasted:
                self.root.clipboard_clear()
        except (tk.TclError, ValueError, KeyError, TypeError):
            self.status.set("Copy the matching tunnel command in Cloudflare first.")
            return
        if (hashlib.sha256(self.tool.read_bytes()).hexdigest() != TOOL_HASH
                or self.gateway.workspace.find_instance() != self.gateway.instance):
            self.status.set("Connector or desktop changed. Sharing refused.")
            return
        self.secret.configure(state="disabled")
        self.start_button.configure(state="disabled")
        try:
            self.server = create_server(self.gateway, host=LOOPBACK, port=PORT, threads=12,
                                        max_request_body_size=self.gateway.max_body + 1,
                                        expose_tracebacks=False, asyncore_loop_timeout=0.25)
            self.listener = Thread(target=self.server.run, daemon=True)
            self.listener.start()
            self.process = subprocess.Popen(
                [str(self.tool), "tunnel", "--no-autoupdate", "run"], cwd=self.directory,
                env={**os.environ, "TUNNEL_TOKEN": token}, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            self.stop()
            self.status.set("Could not bind the private gateway or start the connector.")
            return
        Thread(target=observe, args=(self.process.stderr, self.connected), daemon=True).start()
        self.wait_until = time.monotonic() + CONNECT_TIMEOUT
        self.status.set("Connecting. Access is closed until registration.")
        self.root.after(200, self.tick)

    def tick(self):
        if self.process.poll() is not None or not self.listener.is_alive():
            self.status.set("Stopped. Connector or gateway exited.")
        elif not self.connected.is_set():
            if time.monotonic() < self.wait_until:
                self.root.after(250, self.tick)
                return
            self.status.set("Stopped. Connection timed out.")
        else:
            if self.lease.end is None:
                try:
                    self.lease.connected()
                except (OSError, ValueError):
                    self.stop()
                    self.status.set("Stopped. Could not verify or save the sharing deadline.")
                    return
                end = dt.datetime.fromtimestamp(self.lease.end, BEIJING)
                self.status.set(f"Online. Stop at {end:%Y-%m-%d %H:%M:%S} Beijing.")
                self.check_at = time.monotonic() + 10
            if not self.lease.active():
                self.root.destroy()
                return
            if time.monotonic() >= self.check_at:
                self.check_at = time.monotonic() + 10
                if self.gateway.workspace.find_instance() != self.gateway.instance:
                    self.status.set("Stopped. Original desktop no longer available.")
                    self.stop()
                    return
            self.root.after(500, self.tick)
            return
        self.stop()

    def stop(self):
        self.lease.closed = True
        self.gateway.sharing.close()
        if self.process and self.process.poll() is None:
            self.process.terminate()
        if self.server is not None:
            self.server.close()
            self.server = None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", type=int, help="Cap an existing share at its original Unix deadline.")
    deadline = parser.parse_args().until
    if deadline is not None and not time.time() < deadline <= time.time() + 3600 * HOURS:
        parser.error("Deadline must be within the original share window.")
    directory = Path(os.environ["LOCALAPPDATA"]) / "Local01-Invited"
    try:
        deadline = resume_deadline(DEADLINE, deadline)
        config = json.loads((directory / "gateway.json").read_text(encoding="utf-8-sig"))
        if not Workspace.select(DEFAULT_WORKSPACE).find_instance():
            error("请先双击 GDD 工作台.pyw，等工作台就绪后再打开 Cloudflare 连接器。")
            return
        root = tk.Tk()
        window = OwnerWindow(root, config, directory, deadline)
    except (OSError, ValueError, KeyError, TypeError, tk.TclError, ProjectError):
        error("无法启动连接器。请检查本机网关配置、共享截止时间和工作台状态。")
        return
    try:
        root.mainloop()
    finally:
        window.stop()


if __name__ == "__main__":
    main()
