"""Windows OpenCode v2 loopback adapter (ADR-0011, ADR-0031, AD-2, AD-4)."""

from __future__ import annotations

from base64 import b64encode
from contextlib import closing, contextmanager, nullcontext
from hashlib import file_digest, sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from time import monotonic

from . import opencode_api, opencode_prompt, opencode_receipts, opencode_research, opencode_shared_auth
from .gds_native_scope import stage_skill
from .gds_research import RESEARCH_ID
from .native import NativeOutcome
from .opencode_reply import reply_stream, wait_for_completion
from .paths import pin_directory, pin_project_file, plain_file


_SHARED_AUTH_EXECUTABLE = (Path(__file__).resolve().parents[1] / "logs" / "local01" / "tooling" /
                           "opencode-v2.5.0-shared-auth" / "opencode.exe")
_SHARED_AUTH_SHA256 = "a36efe65c005d6e3b0c79369bc2367e96a8fe612893a8babc22a256b1eac4c4c"
_HOST = "127.0.0.1"
_STARTUP = re.compile(r"server listening on http://127\.0\.0\.1:([0-9]{1,5})(?:\s|$)")
_SESSION = re.compile(r"[A-Za-z0-9_-]{1,128}")
_SYSTEM_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT", "PROGRAMDATA")
_XDG = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")
_SCOPE_CONFIG = {
    "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
    "policies": [
        {"action": action, "resource": "*", "effect": "deny"}
        for action in ("skill.use", "mcp.use", "plugin.use", "tool.use", "websearch.use", "experimental.server.pair")
    ],
}
_GDS_BODY_DIGESTS = {
    "gds-brainstorm-game": "bb5b9bbedb3922b271af1ec38890fa2abf11053634ca38a859f9943d41daa2ef",
    "gds-create-game-brief": "bcaefab7b8de86e96bacfccdeedbe6a901e36a13d5dd1dfacb3f916eb5bfe427",
    "gds-create-narrative": "9c78276e385ec754d15684269cddb5ef48999fde962a8488be557b2fd5f28a7e",
    "gds-domain-research": "084a0f54c0aa83d4c071fc372b6b6b590d651537bf56d29156329c06ae75eb44",
    "gds-gdd": "bc1873bdc2b88435fbb79f5bef399fec4042deab002067a68adab357fc9be557",
    "gds-prd": "7622a72882c1a37b6e25a9df9ba4161bf80f47a48e28e0432803bbcaa8e04ea0",
    "gds-ux": "8c361881d835cf18d1cd2698fa1298acff5f9629d64fb06a56f18bbc23389fcb",
}


class NativeHTTPError(Exception):
    def __init__(self, status):
        self.status = status


class OpenCodeAPI:
    def __init__(self, port, password):
        self.port = port
        credential = b64encode(f"opencode:{password}".encode("ascii")).decode("ascii")
        self.headers = {"Authorization": f"Basic {credential}"}

    def request(self, method, route, payload=None, *, auth=True, timeout=2, max_bytes=1024 * 1024):
        headers = self.headers.copy() if auth else {}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        with closing(HTTPConnection(_HOST, self.port, timeout=timeout)) as connection:
            connection.request(method, route, body, headers=headers)
            with connection.getresponse() as response:
                if response.status >= 400:
                    raise NativeHTTPError(response.status)
                if response.status == 204:
                    return None
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise ValueError("OpenCode response exceeded its size bound.")
        value = json.loads(data)
        return value.get("data", value) if isinstance(value, dict) else value


def _selected_skill(work, directory):
    if work.workflow is None:
        return None
    return stage_skill(directory, ("selected-skills",), work.workflow)


def _environment(directory, password, selected, credential_home):
    environment = {key: os.environ[key] for key in _SYSTEM_ENV if key in os.environ}
    environment.update({
        "USERPROFILE": str(directory), "OPENCODE_PASSWORD": password,
        "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "",
    })
    for variable in _XDG:
        path = directory / variable.lower()
        path.mkdir(exist_ok=True)
        with pin_directory(path) as pinned:
            environment[variable] = str(pinned)
    environment[opencode_shared_auth.STORE_ENV] = str(credential_home / opencode_shared_auth.DATABASE)
    config = directory / "opencode.jsonc"
    scope = _SCOPE_CONFIG
    if selected is not None:
        skill_id = selected.parent.name
        scope = {**_SCOPE_CONFIG, "skills": [str(selected.parent.parent)],
                 "permissions": [*_SCOPE_CONFIG["permissions"],
                                 {"action": "skill", "resource": skill_id, "effect": "allow"}],
                 "policies": [*_SCOPE_CONFIG["policies"],
                              {"action": "skill.use", "resource": skill_id, "effect": "allow"}]}
    if selected is not None and selected.parent.name == RESEARCH_ID:
        scope = opencode_research.search_scope(scope)
    if not plain_file(config, single_link=True):
        with config.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(scope, stream)
    elif json.loads(config.read_text(encoding="utf-8")) != scope:
        raise NativeOutcome("unavailable", "executor_scope_unverified")
    return environment


@contextmanager
def _installed_executable():
    if plain_file(_SHARED_AUTH_EXECUTABLE, single_link=True):
        with pin_project_file(_SHARED_AUTH_EXECUTABLE, protect_contents=True) as pinned:
            with pinned.open("rb") as binary:
                verified = file_digest(binary, "sha256").hexdigest() == _SHARED_AUTH_SHA256
            if verified:
                yield pinned
                return
    raise NativeOutcome("unavailable", "opencode_shared_auth_unavailable")


@contextmanager
def _server(work, directory, selected, endpoint=None):
    password = secrets.token_urlsafe(32)
    operation = work.artifact_key
    log = directory / f"opencode-{operation}.log"
    isolated = endpoint or getattr(work, "offline", False)
    credential_home = nullcontext(directory) if isolated else opencode_shared_auth.profile(work.store.private_root, work.task["workspace_id"])
    with _installed_executable() as executable, credential_home as auth, log.open("xb") as output:
        env = _environment(directory, password, selected, auth)
        if isolated:
            env.pop(opencode_shared_auth.STORE_ENV, None)
        process = subprocess.Popen(
            [str(executable), "serve", "--hostname", _HOST, "--port", "0"],
            cwd=directory, env=opencode_api.configure(env, endpoint) if endpoint else env, stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            work.track_native(process)
            deadline = monotonic() + 12
            while monotonic() < deadline and not work.stop.wait(0.1):
                if process.poll() is not None:
                    raise NativeOutcome("unavailable", "executor_start_failed")
                match = _STARTUP.search(log.read_text(encoding="utf-8", errors="replace")[-8192:])
                if match:
                    port = int(match[1])
                    if not 0 < port < 65536:
                        break
                    yield _verified_api(port, password, process.pid)
                    return
            if work.stop.is_set():
                raise NativeOutcome("paused", "outcome_unknown")
            raise NativeOutcome("unavailable", "executor_start_failed")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)


def _verified_api(port, password, pid):
    api = OpenCodeAPI(port, password)
    try:
        api.request("GET", "/api/info", auth=False)
    except NativeHTTPError as error:
        if error.status != 401:
            raise NativeOutcome("unavailable", "executor_auth_unverified") from error
    else:
        raise NativeOutcome("unavailable", "executor_auth_unverified")
    info = api.request("GET", "/api/info")
    if not isinstance(info, dict) or info.get("pid") != pid or info.get("version") != "2.5.0":
        raise NativeOutcome("unavailable", "executor_version_unverified")
    return api


def _native_session(api, directory, existing):
    if existing is None:
        created = api.request("POST", "/api/session", {"title": "Local 01 design task"})
        session_id = created.get("id") if isinstance(created, dict) else None
    else:
        session_id = existing
    if not isinstance(session_id, str) or not _SESSION.fullmatch(session_id):
        raise NativeOutcome("paused", "outcome_unknown")
    try:
        session = api.request("GET", f"/api/session/{session_id}")
    except NativeHTTPError as error:
        if error.status == 404 and existing is not None:
            raise NativeOutcome("missing_session", "opencode_history_missing") from error
        raise
    location = session.get("location") if isinstance(session, dict) else None
    location_dir = location.get("directory") if isinstance(location, dict) else None
    if (not isinstance(location_dir, str) or Path(location_dir) != directory or session.get("id") != session_id):
        raise NativeOutcome("unavailable", "session_mismatch")
    return session_id


def _available(model):
    return (isinstance(model, dict) and model.get("enabled") is True
            and model.get("status") in ("active", "beta")
            and isinstance(model.get("id"), str))


def _check_scope(api, selected=None):
    plugins = api.request("GET", "/api/plugin")
    # OpenCode can report a partial skill catalog before its policy transform is installed.
    if not isinstance(plugins, list) or not any(
        isinstance(plugin, dict) and plugin.get("id") == "opencode.config.policy" for plugin in plugins
    ):
        raise NativeOutcome("unavailable", "executor_scope_unverified")
    skills = api.request("GET", "/api/skill")
    if selected is None and skills == []:
        return
    if selected is None or not isinstance(skills, list) or len(skills) != 1 or not isinstance(skills[0], dict):
        raise NativeOutcome("unavailable", "executor_scope_unverified")
    skill = skills[0]
    expected_id = selected.parent.name
    if (skill.get("id") != expected_id or skill.get("name") != expected_id
            or not isinstance(skill.get("path"), str) or Path(skill["path"]) != selected
            or not isinstance(skill.get("content"), str)
            or sha256(skill["content"].encode("utf-8")).hexdigest() != _GDS_BODY_DIGESTS.get(expected_id)):
        raise NativeOutcome("unavailable", "executor_scope_unverified")
    return skill["content"]


def _loaded_body(value, body):
    if isinstance(value, str):
        return body in value
    if isinstance(value, list):
        return any(_loaded_body(item, body) for item in value)
    if isinstance(value, dict):
        return any(_loaded_body(item, body) for item in value.values())
    return False


def _ready_scope(api, selected, stop):
    deadline = monotonic() + 3
    while True:
        try:
            return _check_scope(api, selected)
        except NativeOutcome:
            if monotonic() >= deadline or stop.wait(0.25):
                raise


def _await_result(api, work, session_id, previous, prompt_id):
    return wait_for_completion(api, work, session_id,
                               lambda: _parse_messages(_messages(api, session_id), session_id, previous, prompt_id))


def _parse_messages(messages, session_id, previous, prompt_id):
    fresh = [message for message in messages if message["id"] not in previous]
    idle = [message for message in fresh if message.get("type") == "idle"]
    if not idle:
        return None
    if (len(idle) != 1 or len({m["id"] for m in messages}) != len(messages)
            or messages[:len(fresh)] != fresh or any(not m["id"] for m in fresh)
            or any(m.get("sessionID", session_id) != session_id for m in fresh)):
        raise NativeOutcome("paused", "outcome_unknown")
    if isinstance(prompt_id, opencode_receipts.Acknowledged):
        if any(item.get("type") == "system" for item in fresh):
            if {m["id"] for m in messages[len(fresh):]} != previous:
                raise NativeOutcome("paused", "outcome_unknown")
            fresh = prompt_id.without_date_notice(fresh)
        prompt_id = prompt_id.identify(fresh)
    if [m["id"] for m in fresh if m.get("type") == "user"] != [prompt_id]:
        raise NativeOutcome("paused", "outcome_unknown")
    outcome = idle[0].get("outcome")
    answers = [m for m in fresh if m.get("type") == "assistant"]
    finals = [m for m in answers if m.get("finish") == "stop"]
    if (len(finals) != int(outcome == "succeeded")
            or any(m.get("parentID", prompt_id) != prompt_id for m in answers)):
        raise NativeOutcome("paused", "outcome_unknown")
    if finals:
        content = finals[0].get("content")
        if not isinstance(content, list) or any(
            not isinstance(part, dict) or not isinstance(part.get("type"), str)
            or (part["type"] == "text" and not isinstance(part.get("text"), str)) for part in content
        ):
            raise NativeOutcome("paused", "executor_contract_unverified")
        if finals[0] is not answers[0]:
            raise NativeOutcome("paused", "outcome_unknown")
    # A two-record failure may be returned user-first. Never infer order for a reply.
    if (len(fresh) > 2 and (fresh[0] is not idle[0] or fresh[-1]["id"] != prompt_id)):
        raise NativeOutcome("paused", "outcome_unknown")
    if outcome in ("cancelled", "canceled"):
        raise NativeOutcome("cancelled", "native_cancelled")
    if outcome == "failed":
        error = idle[0].get("error")
        category = error.get("type") if isinstance(error, dict) else None
        diagnostics = {"provider.free-limit": "provider_free_limit", "provider.content-filter": "provider_content_filtered"}
        raise NativeOutcome("unavailable", diagnostics.get(category, "model_call_failed"))
    if outcome != "succeeded":
        raise NativeOutcome("paused", "outcome_unknown")
    return {"text": "\n".join(part["text"] for part in content if part["type"] == "text"), "messages": fresh}


def _messages(api, session_id):
    messages = api.request("GET", f"/api/session/{session_id}/message?limit=100")
    if not isinstance(messages, list) or any(
        not isinstance(message, dict) or not isinstance(message.get("id"), str) for message in messages
    ):
        raise NativeOutcome("paused", "outcome_unknown")
    return messages

def _verified_result(work, result, skill_body, urls):
    if skill_body is not None:
        if not any(_loaded_body(message, skill_body) for message in result["messages"]
                   if message.get("type") in ("user", "skill", "synthetic")):
            raise NativeOutcome("paused", "opencode_native_skill_unverified")
        result["native_invocation"] = {"proof": "opencode_native_message",
                                       "skill_sha256": sha256(work.workflow.files["SKILL.md"]).hexdigest()}
    opencode_research.verify_chatgpt_response(result["messages"], opencode_receipts.model(work))
    if urls is not None:
        result["research_urls"] = urls
        if urls:
            result["research_provider"] = opencode_research.PROVIDER
    return result

def run_opencode(work, directory):
    phase = "starting"
    try:
        selected = _selected_skill(work, directory)
        research = work.workflow is not None and work.workflow.workflow.id == RESEARCH_ID
        endpoint, work.bound_model = opencode_api.resolve()
        server = _server(work, directory, selected, endpoint) if endpoint else _server(work, directory, selected)
        with server as api:
            phase = "native_session"
            existing = work.task["session_id"]
            if existing is not None:
                _native_session(api, directory, existing)
            phase = "model_check"
            from . import mechanics_native, mechanics_segments
            available = mechanics_segments.model_probe(work, _available) if getattr(work, "mechanics", None) else _available
            session_id = opencode_research.select_chatgpt(
                api, existing, work.stop, available, NativeHTTPError, research=research, api_key=bool(endpoint),
                expected=work.bound_model, previous=lambda: opencode_receipts.previous(work),
                existing=existing is not None, create_session=lambda: _native_session(api, directory, None),
            )
            work.transition("session_ready", session_id=session_id)
            skill_body = _ready_scope(api, selected, work.stop)
            if getattr(work, "mechanics", None):
                limit = mechanics_segments.capacity(getattr(work, "mechanics_model", None), opencode_api.model_limits())
                parts = mechanics_segments.prepare(work, limit)
                if parts:
                    attempt = work.task.get("run") or {}
                    # ADR-0047: an empty session may be left by a stop before segment one.
                    if selected or skill_body or (existing and (
                            existing != session_id or not attempt.get("generation")
                            or attempt.get("dispatch_state") != "not_sent" or _messages(api, existing))):
                        raise NativeOutcome("paused", "executor_scope_unverified")
                    phase = "prompt"
                    return mechanics_native.opencode(work, directory, api, session_id, endpoint, parts)
            sources = None
            if research:
                sources = (opencode_research.collect_public_sources(
                    api, work.workflow, work.stop, NativeHTTPError, before_search=work.before_send,
                    intent_path=directory / f"{work.artifact_key}.research-query.json",
                ) if work.workflow.research_search else [])
            text = opencode_prompt.request_text(work, selected, research_text=(
                opencode_research.model_prompt(work.workflow, work.task, work.output_schema, sources) if research else None))
            phase = "history"
            previous = {message["id"] for message in _messages(api, session_id)}
            payload = {"text": text, "resume": True}
            if selected is not None:
                skill_id = selected.parent.name
                payload["skills"] = [{"id": skill_id, "name": skill_id}]
            emit = getattr(work, "reply_delta", None)
            work.check_stop()
            with reply_stream(_HOST, api.port, api.headers, session_id, emit) if emit else nullcontext():
                opencode_receipts.prepare(work, text, previous, sources)
                work.before_send(running=True)
                phase = "prompt"
                prompt = api.request("POST", f"/api/session/{session_id}/prompt", payload)
                if not isinstance(prompt, dict) or prompt.get("sessionID") != session_id:
                    raise NativeOutcome("paused", "outcome_unknown")
                prompt_id = prompt.get("id")
                if not isinstance(prompt_id, str) or not _SESSION.fullmatch(prompt_id):
                    raise NativeOutcome("paused", "outcome_unknown")
                prompt_id = opencode_receipts.record(work, prompt_id, previous, sources)
                result = _await_result(api, work, session_id, previous, prompt_id)
            urls = None if sources is None else [source["url"] for source in sources]
            return _verified_result(work, result, skill_body, urls)
    except NativeOutcome:
        if phase != "prompt":
            work.check_stop()
        raise
    except (NativeHTTPError, HTTPException, OSError, ValueError, KeyError, TypeError) as error:
        if phase != "prompt":
            work.check_stop()
        if (phase == "history" or phase == "native_session" and existing) and work.task.get("run", {}).get("dispatch_state") == "not_sent":
            raise NativeOutcome("paused", "dispatch_not_sent") from error
        if phase in ("native_session", "prompt") or work.task.get("run", {}).get("dispatch_state") == "uncertain":
            raise NativeOutcome("paused", "outcome_unknown") from error
        raise NativeOutcome("unavailable", "executor_connection_failed") from error
