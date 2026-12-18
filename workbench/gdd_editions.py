"""A conversation owns a working GDD. Receipts still address immutable revisions (ADR-0031/35)."""

from .paths import ProjectError


def editions(items):
    """Map verified GDD revisions to (stable edition, current revision). Never merge imported originals."""
    owners, members, latest = {}, {}, {}
    for key, item in items.items():
        if (item["native_name"] != "gdd.md" or item["publication"] not in ("current", "manual")
                or item.get("origin_status") == "unverified"):
            continue
        parent = (item.get("parent") or {}).get("version_id")
        thread = item.get("thread_id")
        if parent and parent not in members:
            continue
        if parent and (not items[parent].get("thread_id") or items[parent]["thread_id"] == thread):
            edition = members[parent]
        else:
            edition = owners.get(thread, key) if thread else key
        if thread:
            owners.setdefault(thread, edition)
        members[key] = edition
        # Manual rows replay in commit order. A subsequent native publication can also advance a draft.
        previous = latest.get(edition)
        if (not previous or (item["base_revision"], item["saved_utc"] or "") >=
                (items[previous]["base_revision"], items[previous]["saved_utc"] or "")):
            latest[edition] = key
    return {key: (edition, latest[edition]) for key, edition in members.items()}


def archived(items):
    return {key for key, (_, head) in editions(items).items() if key != head}


def require_current(db, scope, items, parent, thread):
    from .conversation_state import _validate_thread

    if thread:
        _validate_thread(db, scope, thread)
    key = parent["version_id"]
    if key in archived(items):
        raise ProjectError("artifact_changed", "Open the current GDD before saving changes.")
    if thread and thread != parent["thread_id"] and any(
            item["native_name"] == "gdd.md" and item["thread_id"] == thread
            and item["publication"] in ("current", "manual") for item in items.values()):
        raise ProjectError("gdd_thread_occupied", "Open this conversation's existing GDD first.")


def release_selection(db, scope, parent, draft):
    """Return an edited delivery root to selection, never transfer approval or pins to changed bytes."""
    from . import delivery_selection

    if parent["thread_id"] and parent["thread_id"] != draft["thread_id"]:
        return
    state = delivery_selection.active(db, scope)
    if state["root_id"] == parent["version_id"] and "snapshot_id" not in state["pins"]:
        delivery_selection.record(db, scope, state, "edited-" + draft["version_id"], draft["sha256"],
                                  {"root_id": None, "pins": {}})
