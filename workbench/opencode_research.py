"""OpenCode 2.5.0 public research boundary (AD-3, AD-4, ADR-0031)."""

from http.client import HTTPException
import json
from time import monotonic

from .gds_research import RESEARCH_UNAVAILABLE, is_public_https
from .native import NativeOutcome
from .request_policy import research_topic
from .research_discovery import public_topic


LOGIN_REQUIRED = "opencode_research_login_required"
MODEL_UNAVAILABLE = "opencode_research_model_unavailable"
CHAT_LOGIN_REQUIRED = "opencode_chat_login_required"
CHAT_MODEL_UNAVAILABLE = "opencode_chat_model_unavailable"
RESEARCH_AUTH_BLOCKERS = (LOGIN_REQUIRED, MODEL_UNAVAILABLE)
CHAT_AUTH_BLOCKERS = (CHAT_LOGIN_REQUIRED, CHAT_MODEL_UNAVAILABLE)
PROVIDER = "tinyfish"
CHATGPT_MODEL = {"id": "gpt-6.2-sol", "providerID": "openai"}

_STAGE_QUERIES = {
    "step-02-domain-analysis.md": "game industry and market analysis",
    "step-03-competitive-landscape.md": "game competitors and design comparisons",
    "step-04-regulatory-focus.md": "official video game age rating and storefront requirements ESRB PEGI IARC",
    "step-05-technical-trends.md": "game engines platform requirements and technology trends",
    "step-06-research-synthesis.md": "game design research official sources and implementation recommendations",
}


def search_scope(scope):
    return {
        **scope, "websearch": {"provider": PROVIDER},
        "policies": [*scope["policies"], {"action": "websearch.use", "resource": PROVIDER, "effect": "allow"}],
    }


def _matches_chatgpt(model, expected):
    return (isinstance(model, dict) and model.get("providerID") == expected["providerID"]
            and model.get("id") == expected["id"]
            and (model.get("variant") or "default") == expected.get("variant", "default"))


def verify_chatgpt_response(messages, expected=CHATGPT_MODEL):
    replies = [message for message in messages if message.get("type") == "assistant" and message.get("finish") == "stop"]
    if not replies or any(not _matches_chatgpt(reply.get("model"), expected) for reply in replies):
        raise NativeOutcome("invalid_result", "executor_contract_unverified")


def verify_binding(session, session_id, expected=CHATGPT_MODEL):
    if not isinstance(session, dict) or session.get("id") != session_id:
        raise NativeOutcome("unavailable", "session_mismatch")
    if not _matches_chatgpt(session.get("model"), expected):
        raise NativeOutcome("unavailable", "opencode_model_mismatch")


def select_chatgpt(api, session_id, stop, is_available, native_http_error, *, research, existing=False, create_session=None, api_key=False,
                   expected=None, previous=None):
    requested = expected or CHATGPT_MODEL
    def preflight(path):
        # Read-only probes before a possible create/model POST have no native side effect.
        try:
            return api.request("GET", path)
        except (HTTPException, OSError) as error:
            raise NativeOutcome("paused", "dispatch_not_sent") from error
        except native_http_error as error:
            if error.status in (408, 500, 502, 503, 504):
                raise NativeOutcome("paused", "dispatch_not_sent") from error
            raise

    preflight("/api/location")
    has_connection = False
    deadline = monotonic() + 12
    while monotonic() < deadline and not stop.wait(0.4):
        try:
            integration = preflight("/api/integration/openai")
        except native_http_error as error:
            if error.status == 404:
                continue
            raise
        if not isinstance(integration, dict) or integration.get("id") != "openai":
            raise NativeOutcome("unavailable", "executor_contract_unverified")
        connections = integration.get("connections")
        # Exactly one selected credential type. Never silently accept a different account or model.
        if not isinstance(connections, list) or len(connections) != 1:
            continue
        connection = connections[0]
        if not isinstance(connection, dict) or connection.get("status"):
            continue
        if api_key:
            if connection.get("type") != "env":
                continue
        elif connection.get("type") != "credential" or connection.get("method") != "oauth":
            continue
        has_connection = True
        models = preflight("/api/model")
        if not isinstance(models, list):
            raise NativeOutcome("unavailable", "executor_contract_unverified")
        if not any(is_available(m) and m.get("providerID") == requested["providerID"] and m["id"] == requested["id"]
                   and ("variant" not in requested or any(isinstance(v, dict) and v.get("id") == requested["variant"]
                        for v in m.get("variants", []))) for m in models):
            continue
        if session_id is None and not existing:
            session_id = create_session()
        route = f"/api/session/{session_id}"
        if existing:
            session = preflight(route)
            if previous and not _matches_chatgpt(session.get("model"), requested):
                # ADR-0039. Only the verified prior binding may be changed, never an unrelated session.
                verify_binding(session, session_id, previous())
                api.request("POST", route + "/model", {"model": requested})
                session = preflight(route)
        else:
            api.request("POST", route + "/model", {"model": requested})
            session = api.request("GET", route)
        verify_binding(session, session_id, requested)
        return session_id
    if stop.is_set():
        raise NativeOutcome("paused", "outcome_unknown")
    if api_key:
        from .opencode_api import UNAVAILABLE
        raise NativeOutcome("paused", UNAVAILABLE)
    if research:
        raise NativeOutcome("retryable", MODEL_UNAVAILABLE if has_connection or api_key else LOGIN_REQUIRED)
    raise NativeOutcome("paused", CHAT_MODEL_UNAVAILABLE if has_connection or api_key else CHAT_LOGIN_REQUIRED)


def model_prompt(workflow, task, schema, sources):
    return (workflow.research_prompt(task, public_sources=sources)
            + "\nReturn one JSON object only. Use the exact field names in this schema. Include every required key, "
            "and put the exact available menu values in choices. Keep the required Markdown headings in stage_output. "
            "For a blocked response, put the reason in question and set stage_output to the empty string. "
            "Do not rename any field.\n"
            + json.dumps(schema, ensure_ascii=False))


class SearchFailure(NativeOutcome):
    """Keep the retry checkpoint contract and record only a bounded, public reason."""

    def __init__(self, status=None):
        super().__init__("retryable", RESEARCH_UNAVAILABLE)
        if status == 429:
            self.reason = "Search provider rate or quota limit reached (HTTP 429)."
        elif status in (401, 403):
            self.reason = f"Search provider refused access (HTTP {status})."
        else:
            self.reason = "Search provider unavailable or returned no verifiable results."


def _search_request(api, stop, native_http_error, *args, before_search=None, **kwargs):
    from .operation_access import check_write
    from .paths import ProjectError
    try:
        check_write()
    except ProjectError as error:
        raise NativeOutcome("paused", "dispatch_not_sent") from error
    if before_search is not None:
        before_search(running=True)
    try:
        return api.request(*args, **kwargs)
    except (native_http_error, HTTPException, OSError, ValueError) as error:
        # A gateway failure after POST does not prove the provider rejected the search.
        rejected = isinstance(error, native_http_error) and error.status in (400, 401, 403, 404, 405, 413, 415, 422, 429)
        if stop.is_set() or (before_search is not None and not rejected):
            raise NativeOutcome("paused", "outcome_unknown") from error
        raise SearchFailure(error.status if isinstance(error, native_http_error) else None) from error


def collect_public_sources(api, workflow, stop, native_http_error, *, before_search, intent_path=None):
    if not getattr(workflow, "research_search", True):
        raise NativeOutcome("unavailable", "executor_contract_unverified")
    confirmed = public_topic(workflow)
    if not research_topic(confirmed):
        raise NativeOutcome("unavailable", "restricted_request")
    deadline = monotonic() + 12
    while monotonic() < deadline and not stop.is_set():
        providers = _search_request(api, stop, native_http_error, "GET", "/api/websearch/provider")
        if (isinstance(providers, list) and len(providers) == 1 and isinstance(providers[0], dict)
                and providers[0].get("id") == PROVIDER):
            break
        stop.wait(0.4)
    else:
        if stop.is_set():
            raise NativeOutcome("paused", "outcome_unknown")
        raise SearchFailure()

    phase = workflow.steps[0].rsplit("/", 1)[-1]
    goal = _STAGE_QUERIES.get(phase)
    if not goal:
        raise NativeOutcome("unavailable", "executor_contract_unverified")
    topic = " ".join(confirmed.split())[:600]
    query = f"{goal} for game topic {topic}" if phase == "step-04-regulatory-focus.md" else f"{topic} {goal}"
    if intent_path is not None and not stop.is_set():
        with intent_path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump({"provider": PROVIDER, "phase": phase, "dispatch": "intent_recorded", "guard": "before_send"}, stream)
    if stop.is_set():
        raise NativeOutcome("paused", "outcome_unknown")
    response = _search_request(api, stop, native_http_error, "POST", "/api/websearch",
                               {"providerID": PROVIDER, "query": query}, timeout=30, before_search=before_search)
    if stop.is_set():
        raise NativeOutcome("paused", "outcome_unknown")
    if not isinstance(response, dict) or response.get("providerID") != PROVIDER:
        raise SearchFailure()
    results = response.get("results")
    if not isinstance(results, list):
        raise SearchFailure()
    evidence = {}
    for item in results:
        if not isinstance(item, dict) or not is_public_https(item.get("url")):
            continue
        url = item["url"]
        title = item.get("title")
        excerpt = item.get("content")
        evidence.setdefault(url, {"url": url, "title": title[:280] if isinstance(title, str) else "",
                                  "excerpt": excerpt[:1800] if isinstance(excerpt, str) else ""})
        if len(evidence) == 12:
            break
    if not evidence:
        raise SearchFailure()
    return list(evidence.values())
