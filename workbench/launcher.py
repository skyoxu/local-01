"""Open the verified Local 01 service with a native Windows retry dialog."""

import argparse
import ctypes
from ctypes import wintypes
import http.client
import os
from tempfile import NamedTemporaryFile
from time import monotonic, sleep

from ._private_state import instance_directory
from .browser import TICKET_LIFETIME, TICKET_ROUTE, TICKET_STATUS_ROUTE, bootstrap_form
from .instance import DEFAULT_WORKSPACE, ensure_instance
from .paths import ProjectError


def open_workspace(workspace) -> None:
    instance = ensure_instance(workspace)
    directory = instance_directory()
    deadline = monotonic() + TICKET_LIFETIME
    ticket = instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    with NamedTemporaryFile(
        dir=directory, mode="w", encoding="utf-8", newline="\n", suffix=".html", delete_on_close=False,
    ) as page:
        page.write(bootstrap_form(instance.url, ticket))
        page.close()
        os.startfile(page.name)
        while monotonic() < deadline:
            if instance.request("POST", TICKET_STATUS_ROUTE, {"ticket": ticket})["connected"]:
                return
            sleep(0.25)
    raise ProjectError(
        "browser_connection", "The browser did not complete the local connection. Check the browser and retry.",
    )


def retry_dialog(error: Exception) -> bool:
    message_box = ctypes.WinDLL("user32", use_last_error=True).MessageBoxW
    message_box.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
    message_box.restype = ctypes.c_int
    retry_cancel_error = 0x02 | 0x10 | 0x10000
    retry_button = 4
    return message_box(None, str(error), "Local 01 could not open", retry_cancel_error) == retry_button


def main() -> int:
    parser = argparse.ArgumentParser(description="Open the verified Local 01 workbench.")
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE, help="Path to the selected workbench.")
    workspace = parser.parse_args().workspace
    while True:
        try:
            open_workspace(workspace)
            return 0
        except (KeyError, TypeError, ValueError):
            if not retry_dialog(ProjectError("service_response", "Could not verify the workbench response. Check the local service and retry.")):
                return 1
        except (ProjectError, OSError, http.client.HTTPException) as error:
            if not retry_dialog(error):
                return 1
