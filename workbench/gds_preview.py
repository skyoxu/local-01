"""Display-only draft recovery for failed structured responses (ADR-0041)."""

from .gds_workflow import json_object


def body(text):
    if not isinstance(text, str) or len(text) > 262144:
        return ""
    try:
        result = json_object(text)
    except (ValueError, TypeError, RecursionError):
        # Never mirror a broken transport envelope or its hidden metadata.
        if text.lstrip().startswith(("{", "[", "```json")):
            return ""
        parts = [text]
    else:
        parts = [result.get("stage_output")]
        items = result.get("artifacts")
        if isinstance(items, list):
            parts.extend(item.get("markdown") for item in items if isinstance(item, dict))
        parts.append(result.get("question"))
    draft = "\n\n".join(p for p in parts if isinstance(p, str) and p.strip())
    if "\x00" in draft:
        return ""
    encoded = draft.encode("utf-8", "replace")
    return (encoded[:65536].decode("utf-8", "ignore") +
            ("\n…（仅显示前 64 KiB）" if len(encoded) > 65536 else ""))


def rejected(work, error, text, native, urls):
    from .gds_research import observed_urls
    if error.status != "invalid_result" or error.diagnostic != "invalid_gds_result":
        return None
    saved = dict(work.workflow.saved_checkpoint)
    proof = native.get("native_invocation", {}).get("proof")
    observed = work.workflow.research_search and urls and proof in ("codex_native_rollout", "opencode_native_message")
    draft = body(text)
    if not observed and not draft:
        return None
    if observed:
        saved["research_urls"] = observed_urls(saved.get("research_urls", ()), urls)
    if draft:
        saved["unaccepted_draft"] = draft
    return saved
