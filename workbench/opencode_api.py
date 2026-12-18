"""Local 01 model catalog and dispatch selection. ADR-0034/35/39."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .native import NativeOutcome
from .paths import ProjectError, pin_directory, pin_project_file, plain_file

CONFIG = Path(__file__).resolve().parents[1] / "runtime" / "openai.local.json"
TEMPLATE = CONFIG.parent.parent / "openai.example.json"
_LIMITS = ContextVar("model_limits", default=None)
_SELECTION = ContextVar("opencode_selection", default=None)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
EFFORTS = ("default", "none", "minimal", "low", "medium", "high", "xhigh", "max")
INVALID = "opencode_config_invalid"
STALE = "opencode_selection_changed"
UNAVAILABLE = "opencode_configured_model_unavailable"
BLOCKERS = (INVALID, STALE, UNAVAILABLE, "opencode_api_invalid")


@dataclass(frozen=True)
class Endpoint:
    base: str
    key: str = field(repr=False)
    models: tuple = ()


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError
    return obj


def _read(path):
    with pin_directory(path.parent) as parent:
        target = parent / path.name
        if not plain_file(target, single_link=True) or target.stat().st_size > 16384:
            raise ValueError
        with pin_project_file(target, protect_contents=True) as approved:
            return json.loads(approved.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)


def _endpoint(data, models):
    options = data["provider"]["openai"]["options"]
    base, key = options["baseURL"].rstrip("/"), options["apiKey"].strip()
    if not re.fullmatch(r"[a-zA-Z0-9._~+/=-]{8,1024}", key) or key.lower() in ("your_api_key","replace_me"):
        raise ValueError
    parsed = urlsplit(base)
    if (not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[\w.~/-]*)?", base, re.ASCII)
            or not parsed.hostname or parsed.port == 0 or ".." in base):
        raise ValueError
    if not parsed.path:
        base += "/v1"
    return Endpoint(base, key, tuple(models))


def _load():
    try:
        if not CONFIG.exists() and not CONFIG.is_symlink():
            # A fresh install may use the built-in subscription list. Never read keys from the example.
            data = {"mode":"subscription","models":_read(TEMPLATE)["models"]}
        else:
            data = _read(CONFIG)
        mode = data["mode"]
        if mode not in ("subscription", "api") or not isinstance(data["models"], list):
            raise ValueError
        models, seen, names = [], set(), set()
        if len(data["models"]) > 40:
            raise ValueError
        for entry in data["models"]:
            identity, name, effort = entry["id"], entry["name"].strip(), entry["reasoningEffort"]
            if (not _ID.fullmatch(identity) or identity in ("constructor","prototype","__proto__")
                    or not name or not name.isprintable() or len(name)>64 or identity in seen or name in names
                    or effort not in EFFORTS or type(entry["subscription"]) is not bool):
                raise ValueError
            seen.add(identity)
            names.add(name)
            if mode == "api" or entry["subscription"]:
                limits = {k:entry[k] for k in ("contextWindow","maxInputTokens","maxOutputTokens") if k in entry}
                if any(type(v) is not int or not 1 <= v <= 100000000 for v in limits.values()):
                    raise ValueError
                models.append(dict(id=identity, name=name, reasoningEffort=effort, **limits))
        if not models:
            raise ValueError
    except (ProjectError, OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
        raise NativeOutcome("paused", INVALID) from None
    endpoint, error = None, None
    if mode == "api":
        try:
            endpoint = _endpoint(data, models)
        except (ValueError, KeyError, AttributeError, TypeError):
            error = "opencode_api_invalid"
    version = sha256(json.dumps([mode, models, endpoint.base if endpoint else None]).encode()).hexdigest()
    return dict(mode=mode, models=models, revision=version, error=error), endpoint


def catalog():
    try:
        return _load()[0]
    except NativeOutcome:
        return dict(mode="invalid", models=[], revision="", error=INVALID)


def bind(handler, body):
    if "_model" not in body:
        return
    choice = body.pop("_model")
    if (not isinstance(choice, dict) or set(choice) != {"id","revision"}
            or not _ID.fullmatch(str(choice["id"])) or not isinstance(choice["id"],str)
            or not re.fullmatch("[0-9a-f]{64}", str(choice["revision"]))):
        raise ProjectError("invalid_request", "Choose a configured model.")
    handler.boundaries.callback(_SELECTION.reset, _SELECTION.set(choice))


def resolve():
    catalog, endpoint = _load()
    if catalog["error"]:
        raise NativeOutcome("paused", catalog["error"])
    selection = _SELECTION.get()
    item = catalog["models"][0]
    if selection is not None:
        item = next((m for m in catalog["models"] if m["id"] == selection["id"]), None)
        if not item or catalog["revision"] != selection["revision"]:
            raise NativeOutcome("paused", STALE)
    model = dict(id=item["id"], providerID="openai")
    if item["reasoningEffort"] != "default":
        model["variant"] = item["reasoningEffort"]
    _SELECTION.set({"revision":catalog["revision"], "id":item["id"]})
    _LIMITS.set({k:item[k] for k in ("contextWindow","maxInputTokens","maxOutputTokens") if k in item})
    return endpoint, model


def model_limits():
    return _LIMITS.get()


def verified(model):
    return (isinstance(model,dict) and set(model) in ({"id","providerID"},{"id","providerID","variant"})
            and model["providerID"] == "openai" and isinstance(model["id"],str) and _ID.fullmatch(model["id"])
            and model.get("variant", "default") in EFFORTS)


def configure(env, endpoint):
    from .opencode_shared_auth import STORE_ENV
    env.pop(STORE_ENV, None)
    env["OPENAI_API_KEY"] = endpoint.key
    provider = {"settings":{"baseURL":endpoint.base}}
    if endpoint.models:
        # Use only the built-in OpenAI transport. Never load arbitrary packages or plugins from the file.
        provider["models"] = {}
        for item in endpoint.models:
            identity, effort = item["id"], item["reasoningEffort"]
            spec = {"id":identity, "package":"@opencode/ai/providers/openai"}
            if effort != "default":
                spec["variants"] = [{"id":effort, "settings":{"reasoningEffort":effort}}]
            provider["models"][identity] = spec
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"providers":{"openai":provider}})
    return env
