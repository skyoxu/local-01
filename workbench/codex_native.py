"""Start and resume exact Windows Codex CLI threads using bounded JSONL (ADR-0031, AD-3, AD-4)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
from time import monotonic
from uuid import UUID
from xml.etree import ElementTree

from .codex_reply import run_reply_turn
from .codex_skill_scope import (
    cached_search_allowed, capture_rollout_boundary, selected_skill_flags, verify_native_skill, verify_saved_thread,
)
from .gds_native_scope import stage_skill
from .gds_research import RESEARCH_UNAVAILABLE, collect_search_results
from .native import NativeOutcome
from .paths import plain_file


_EXECUTABLE = Path.home() / "AppData" / "Local" / "Programs" / "CodexCLI" / "0.173.0" / "codex.exe"
_VERSION = b"codex-cli 0.173.0"
_SYSTEM_ENV = {
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT", "PROGRAMDATA", "USERPROFILE",
    "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH", "CODEX_HOME", "HTTPS_PROXY", "HTTP_PROXY",
    "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
    "CODEX_TASK_WORKSPACE_NODE", "CODEX_TASK_WORKSPACE_VERIFYING_IDENTITY",
}
_POLICY_PREFIXES = ("CODEX_SANDBOX_", "CODEX_WINDOWS_SANDBOX_", "CODEX_POLICY_")
_DISABLED_FEATURES = (
    "apps", "plugins", "shell_tool", "shell_snapshot", "skill_search", "skill_mcp_dependency_install",
    "memories", "tool_suggest", "multi_agent_v2", "sleep_tool", "browser_use", "browser_use_external",
    "browser_use_full_cdp_access", "in_app_browser", "in_app_local_automation", "view_image", "computer_use",
    "incremental_tools", "incremental_tools_legacy", "incremental_tools_legacy_gcp",
    "deferred_tool_world_state", "prediction_preserve_parent_tools", "retain_client_tool_outputs",
)
_MCP_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_MARKER = "LOCAL01_NATIVE_SCOPE_PROBE"
_EVENT_LIMIT = 2 * 1024 * 1024
_CONTEXT_SHAPES = {
    "environment_context": (set(), {"cwd", "shell", "current_date", "timezone", "filesystem"}),
    "cwd": (set(), set()), "shell": (set(), set()), "current_date": (set(), set()), "timezone": (set(), set()),
    "filesystem": (set(), {"workspace_roots", "permission_profile"}),
    "workspace_roots": (set(), {"root"}),
    "root": (set(), set()),
    "permission_profile": ({"type"}, {"file_system"}),
    "file_system": ({"type"}, {"entry"}),
    "entry": ({"access"}, {"special"}),
    "special": (set(), set()),
}


def _environment():
    return {
        key: value for key, value in os.environ.items()
        if key.upper() in _SYSTEM_ENV or key.upper().startswith(_POLICY_PREFIXES)
    }


def _checked_cli(args, directory, env, *, json_response=True):
    try:
        result = subprocess.run(
            [str(_EXECUTABLE), *args], cwd=directory, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=12,
        )
        if result.returncode or len(result.stdout) > _EVENT_LIMIT:
            raise NativeOutcome("unavailable", "codex_scope_unverified")
        return json.loads(result.stdout) if json_response else result.stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise NativeOutcome("unavailable", "codex_scope_unverified") from error


def _preflight(directory, env, *, research=False):
    if not plain_file(_EXECUTABLE, single_link=True):
        raise NativeOutcome("unavailable", "codex_not_installed")
    if _checked_cli(["--version"], directory, env, json_response=False) != _VERSION:
        raise NativeOutcome("unavailable", "codex_scope_unverified")
    flags = [
        "-c", "project_doc_max_bytes=0", "-c", "skills.include_instructions=false",
        "-c", "agents.enabled=false", "-c", "notify=[]", "--enable", "skip_host_skill_discovery",
    ]
    if not research:
        flags.extend(("-c", 'web_search="disabled"'))
    for feature in _DISABLED_FEATURES:
        flags.extend(("--disable", feature))
    servers = _checked_cli([*flags, "mcp", "list", "--json"], directory, env)
    for name in _enabled_mcp(servers):
        flags.extend(("-c", f"mcp_servers.{name}.enabled=false"))
    if _enabled_mcp(_checked_cli([*flags, "mcp", "list", "--json"], directory, env)):
        raise NativeOutcome("unavailable", "codex_scope_unverified")
    items = _checked_cli([*flags, "debug", "prompt-input", _MARKER], directory, env)
    _verify_prompt_scope(items, directory)
    return flags


def _enabled_mcp(servers):
    if not isinstance(servers, list) or any(
        not isinstance(server, dict) or not isinstance(server.get("name"), str)
        or not _MCP_NAME.fullmatch(server["name"]) or type(server.get("enabled")) is not bool
        for server in servers
    ):
        raise NativeOutcome("unavailable", "codex_scope_unverified")
    return [server["name"] for server in servers if server["enabled"]]


def _verify_prompt_scope(items, directory):
    try:
        if not isinstance(items, list):
            raise ValueError
        user_inputs = []
        for item in items:
            if item.get("type") == "additional_tools":
                if item.get("tools") != []:
                    raise ValueError
                continue
            if item.get("type") != "message" or item.get("role") not in ("system", "developer", "user"):
                raise ValueError
            text = "\n".join(part["text"] for part in item["content"])
            if "<skills>" in text or "<INSTRUCTIONS>" in text:
                raise ValueError
            if item["role"] == "user":
                user_inputs.append(text.strip())
        if len(user_inputs) != 2 or user_inputs[1] != _MARKER:
            raise ValueError
        environment = ElementTree.fromstring(user_inputs[0])
        if environment.tag != "environment_context" or Path(environment.findtext("cwd", "")) != directory:
            raise ValueError
        _check_context_shape(environment)
    except (ValueError, AttributeError, KeyError, TypeError, ElementTree.ParseError) as error:
        raise NativeOutcome("unavailable", "codex_scope_unverified") from error


def _check_context_shape(element):
    attributes, allowed_children = _CONTEXT_SHAPES[element.tag]
    tags = [child.tag for child in element]
    if element.attrib.keys() != attributes or not set(tags) <= allowed_children:
        raise ValueError
    if element.tag not in ("workspace_roots", "file_system") and len(set(tags)) != len(tags):
        raise ValueError
    if allowed_children and (element.text or "").strip():
        raise ValueError
    for child in element:
        if (child.tail or "").strip():
            raise ValueError
        _check_context_shape(child)


def _known_session(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


@dataclass
class Transcript:
    session_id: str | None = None
    terminal: str | None = None
    text: str | None = None
    research_urls: set[str] | None = None

    def consume(self, work, line):
        event = json.loads(line)
        if not isinstance(event, dict):
            raise NativeOutcome("paused", "outcome_unknown")
        kind = event.get("type")
        if kind == "thread.started":
            session_id = event.get("thread_id")
            if not _known_session(session_id) or self.session_id is not None:
                raise NativeOutcome("paused", "outcome_unknown")
            if work.task["session_id"] not in (None, session_id):
                raise NativeOutcome("paused", "session_mismatch")
            self.session_id = session_id
            work.transition("session_ready", session_id=session_id)
        elif kind == "turn.started" and self.session_id is not None:
            work.transition("running")
        elif kind in ("item.started", "item.completed", "item.updated"):
            item = event.get("item")
            category = item.get("type") if isinstance(item, dict) else None
            if category == "web_search" and self.research_urls is not None:
                if kind == "item.completed":
                    collect_search_results(self.research_urls, item)
                return
            if category not in ("agent_message", "reasoning", "error"):
                raise NativeOutcome("paused", "codex_scope_unverified")
            if kind == "item.completed" and category == "agent_message":
                self.text = item.get("text")
        elif kind in ("turn.completed", "turn.failed"):
            self.terminal = kind


def _read_jsonl(work, process, path, *, research=False):
    transcript = Transcript(research_urls=set() if research else None)
    deadline = monotonic() + 180
    remainder = b""
    received = 0
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(65536)
            if chunk:
                received += len(chunk)
                if received > _EVENT_LIMIT:
                    raise NativeOutcome("paused", "outcome_unknown")
                *lines, remainder = (remainder + chunk).split(b"\n")
                for line in lines:
                    if line.strip():
                        transcript.consume(work, line)
                continue
            if process.poll() is not None:
                if remainder.strip():
                    transcript.consume(work, remainder)
                return transcript
            if monotonic() >= deadline or work.stop.wait(0.15):
                raise NativeOutcome("paused", "outcome_unknown")


def _prepare_files(directory, work, skill_id=None):
    key = work.artifact_key
    output = directory / (key + ".codex.jsonl")
    error = directory / (key + ".codex.stderr")
    request = directory / (key + ".request.txt")
    schema = directory / (key + ".schema.json")
    with request.open("x", encoding="utf-8", newline="\n") as stream:
        if skill_id is not None:
            stream.write("$" + skill_id + "\n")
        stream.write(work.model_prompt)
    with schema.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(work.output_schema, stream)
    return output, error, request, schema


def run_codex(work, directory):
    if getattr(work, "mechanics", None):
        from . import mechanics_native, mechanics_segments
        parts = mechanics_segments.prepare(work, mechanics_segments.capacity())
        if parts:
            if work.task["session_id"]:
                raise NativeOutcome("paused", "executor_scope_unverified")
            return mechanics_native.codex(work, directory, parts, _run)
    return _run(work, directory)


def _run(work, directory):
    env = _environment()
    workflow = work.workflow
    research = workflow is not None and workflow.research_search
    flags = _preflight(directory, env, research=research)
    if research and not cached_search_allowed(_EXECUTABLE, flags, directory, env):
        raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)
    skill_id = None
    if workflow is not None:
        selected = stage_skill(directory, (".agents", "skills"), workflow)
        flags = selected_skill_flags(_EXECUTABLE, flags, directory, env, selected)
        skill_id = workflow.workflow.id
    work.check_stop()
    prior = work.task["session_id"]
    if prior is not None:
        if not _known_session(prior):
            raise NativeOutcome("unavailable", "session_mismatch")
        verify_saved_thread(_EXECUTABLE, flags, directory, env, prior)
    if getattr(work, "reply_delta", None) is not None:
        return run_reply_turn(_EXECUTABLE, flags, work, directory, env, prior)
    boundary = capture_rollout_boundary(env, prior) if workflow is not None and prior is not None else None
    output, error, request, schema = _prepare_files(directory, work, skill_id)
    args = [str(_EXECUTABLE), *flags, "exec", "--sandbox", "read-only", "--cd", str(directory),
            "--skip-git-repo-check", "--json", "--output-schema", str(schema)]
    if prior is not None:
        args.extend(("resume", prior))
    args.append("-")
    with request.open("rb") as stdin, output.open("xb") as stdout, error.open("xb") as stderr:
        work.before_send()
        process = subprocess.Popen(
            args, cwd=directory, env=env, stdin=stdin, stdout=stdout, stderr=stderr,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            work.track_native(process)
            transcript = _read_jsonl(work, process, output, research=research)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
    if process.returncode == 0 and transcript.terminal == "turn.completed" and transcript.session_id is not None:
        result = {"text": transcript.text, "exit_code": process.returncode, "thread_id": transcript.session_id}
        if workflow is not None:
            result["native_invocation"] = verify_native_skill(
                env, transcript.session_id, selected, workflow.files["SKILL.md"], boundary,
            )
        if research:
            result["research_urls"] = sorted(transcript.research_urls)
        return result
    if prior is not None and transcript.session_id is None:
        raise NativeOutcome("paused", "outcome_unknown")
    if transcript.terminal == "turn.failed" or (transcript.session_id is None and process.returncode):
        raise NativeOutcome("unavailable", "codex_turn_failed")
    raise NativeOutcome("paused", "outcome_unknown")
