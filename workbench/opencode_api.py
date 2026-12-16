"""Select a local API configuration before any model dispatch (ADR-0034/38)."""
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPException, HTTPSConnection
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .opencode_research import CHATGPT_MODEL
from .paths import ProjectError, pin_directory, pin_project_file, plain_file

CONFIG = Path(__file__).resolve().parents[1] / "runtime" / "openai.local.json"


@dataclass(frozen=True)
class Endpoint:
    base: str
    key: str = field(repr=False)


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError
    return obj


def _read(path):
    if not path.exists():
        return None
    with pin_directory(path.parent) as parent:
        target = parent / path.name
        if not plain_file(target, single_link=True) or target.stat().st_size > 16384:
            return None
        with pin_project_file(target, protect_contents=True) as approved:
            data = json.loads(approved.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    # Accept only OpenAI fields. No plugins, hooks, provider packages or arbitrary substitutions.
    options = data["provider"]["openai"]["options"]
    base, key = options["baseURL"].rstrip("/"), options["apiKey"].strip()
    if not re.fullmatch(r"[a-zA-Z0-9._~+/=-]{8,1024}", key) or key.lower() in ("your_api_key","replace_me"):
        return None
    parsed = urlsplit(base)
    if (not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[\w.~/-]*)?", base, re.ASCII)
            or not parsed.hostname or parsed.port == 0 or ".." in base):
        return None
    if not parsed.path:
        base += "/v1"
    return Endpoint(base, key)


def _connected(endpoint):
    # Never follow redirects carrying a key. Read the model catalog without a project or prompt.
    url = urlsplit(endpoint.base)
    with closing(HTTPSConnection(url.hostname, url.port or 443, timeout=3)) as conn:
        conn.request("GET", url.path+"/models", headers={"Authorization":"Bearer "+endpoint.key,
                                                       "Accept":"application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                return False
            data = response.read(1048577)
            if len(data)>1048576:
                return False
            models = json.loads(data).get("data")
            return isinstance(models,list) and any(isinstance(m,dict) and m.get("id")==CHATGPT_MODEL["id"]
                                                   for m in models)


def choose():
    try:
        endpoint = _read(CONFIG)
        return endpoint if endpoint and _connected(endpoint) else None
    except (ProjectError, HTTPException, OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
        return None


def configure(env, endpoint):
    # Keep the existing task config immutable. Never mount the workspace OAuth store in API mode.
    from .opencode_shared_auth import STORE_ENV
    env.pop(STORE_ENV, None)
    env["OPENAI_API_KEY"] = endpoint.key
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"providers":{"openai":{"settings":{"baseURL":endpoint.base}}}})
    return env
