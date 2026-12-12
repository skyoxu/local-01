"""OpenCode 2.5.0 public research boundary (AD-3, AD-4, ADR-0031)."""

from http.client import HTTPException
import json
from time import monotonic

from .gds_research import RESEARCH_UNAVAILABLE, is_public_https
from .native import NativeOutcome
from .request_policy import research_topic


LOGIN_REQUIRED = "opencode_research_login_required"
MODEL_UNAVAILABLE = "opencode_research_model_unavailable"
CHAT_LOGIN_REQUIRED = "opencode_chat_login_required"
CHAT_MODEL_UNAVAILABLE = "opencode_chat_model_unavailable"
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


def _matches_chatgpt(model):
    return (isinstance(model, dict) and all(model.get(key) == value for key, value in CHATGPT_MODEL.items())
            and model.get("variant") in (None, "default"))


def verify_chatgpt_response(messages):
    replies = [message for message in messages if message.get("type") == "assistant" and message.get("finish") == "stop"]
    if not replies or any(not _matches_chatgpt(reply.get("model")) for reply in replies):
        raise NativeOutcome("invalid_result", "executor_contract_unverified")


def select_chatgpt(api, session_id, stop, is_available, native_http_error, *, research):
    api.request("GET", "/api/location")
    has_oauth = False
    deadline = monotonic() + 12
    while monotonic() < deadline and not stop.wait(0.4):
        try:
            integration = api.request("GET", "/api/integration/openai")
        except native_http_error as error:
            if error.status == 404:
                continue
            raise
        if not isinstance(integration, dict) or integration.get("id") != "openai":
            raise NativeOutcome("unavailable", "executor_contract_unverified")
        connections = integration.get("connections")
        # A task profile has one native ChatGPT login. Do not select an API key or fall back to free models.
        if not isinstance(connections, list) or len(connections) != 1:
            continue
        connection = connections[0]
        if (not isinstance(connection, dict) or connection.get("type") != "credential"
                or connection.get("method") != "oauth" or connection.get("status")):
            continue
        has_oauth = True
        models = api.request("GET", "/api/model")
        if not isinstance(models, list):
            raise NativeOutcome("unavailable", "executor_contract_unverified")
        if not any(is_available(model) and all(model.get(key) == value for key, value in CHATGPT_MODEL.items())
                   for model in models):
            continue
        route = f"/api/session/{session_id}"
        api.request("POST", route + "/model", {"model": CHATGPT_MODEL})
        session = api.request("GET", route)
        bound = session.get("model") if isinstance(session, dict) and session.get("id") == session_id else None
        if not _matches_chatgpt(bound):
            raise NativeOutcome("unavailable", "executor_contract_unverified")
        return
    if stop.is_set():
        raise NativeOutcome("paused", "outcome_unknown")
    if research:
        raise NativeOutcome("retryable", MODEL_UNAVAILABLE if has_oauth else LOGIN_REQUIRED)
    raise NativeOutcome("paused", CHAT_MODEL_UNAVAILABLE if has_oauth else CHAT_LOGIN_REQUIRED)


def model_prompt(workflow, task, schema, sources):
    return (workflow.research_prompt(task, public_sources=sources)
            + "\nReturn one JSON object only. Use the exact field names in this schema. Include every required key, "
            "and put the exact available menu values in choices. Keep the required Markdown headings in stage_output. "
            "For a blocked response, put the reason in question and set stage_output to the empty string. "
            "Use Simplified Chinese for creator-facing prose when the topic is in Chinese. Do not rename any field.\n"
            + json.dumps(schema, ensure_ascii=False))


def _search_request(api, stop, native_http_error, *args, **kwargs):
    try:
        return api.request(*args, **kwargs)
    except (native_http_error, HTTPException, OSError, ValueError) as error:
        if stop.is_set():
            raise NativeOutcome("paused", "outcome_unknown") from error
        raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE) from error


def collect_public_sources(api, workflow, stop, native_http_error, *, intent_path=None):
    if not research_topic(workflow.initial_prompt):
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
        raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)

    phase = workflow.steps[0].rsplit("/", 1)[-1]
    goal = _STAGE_QUERIES.get(phase)
    if not goal:
        raise NativeOutcome("unavailable", "executor_contract_unverified")
    topic = " ".join(workflow.initial_prompt.split())[:600]
    query = f"{goal} for game topic {topic}" if phase == "step-04-regulatory-focus.md" else f"{topic} {goal}"
    if intent_path is not None and not stop.is_set():
        with intent_path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump({"provider": PROVIDER, "phase": phase, "dispatch": "intent_recorded"}, stream)
    if stop.is_set():
        raise NativeOutcome("paused", "outcome_unknown")
    response = _search_request(api, stop, native_http_error, "POST", "/api/websearch",
                               {"providerID": PROVIDER, "query": query}, timeout=30)
    if stop.is_set():
        raise NativeOutcome("paused", "outcome_unknown")
    if not isinstance(response, dict) or response.get("providerID") != PROVIDER:
        raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)
    results = response.get("results")
    if not isinstance(results, list):
        raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)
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
        raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)
    return list(evidence.values())
