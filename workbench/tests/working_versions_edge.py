"""Paired Edge, synthetic provider and real thread-owned publications. ADR-0055."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import artifact_catalog, project_chat, brief_progress
from workbench.execution import RESUME_ROUTE
from workbench.execution_intent import _OWNER
from workbench.tests.test_guide_brief import DATA, envelope
from workbench.tests.studio_workflow_edge import ROOT, Workspace, create, harness, service, until
from workbench.tests.test_delivery_repair import adapter, PATCH


def prepare(server, counts):
    scope = create(server, "Harbor")
    publish = adapter(counts, PATCH)

    def respond(work, directory):
        if work.design_flow:
            counts["guide"] += 1
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            brief = not work.task["operation_id"].startswith("draft")
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                            workflow_id="gds-create-game-brief" if brief else "gds-gdd",
                                            mode="create" if brief else "draft", source_id=""))}
        if work.workflow and work.workflow.workflow.id == brief_progress.ID and work.workflow.mode == "guided":
            work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
            work.before_send(running=True)
            if work.prompt == "采纳简报":
                return {"text": envelope(brief_progress.REVIEW, DATA, "", state="completed", stage_output="")}
            return {"text": envelope(brief_progress.REVIEW, DATA)}
        if work.workflow and work.workflow.workflow.id == "gds-gdd":
            assert ("Brief only" in work.workflow.selected_brief) == (counts["guide"] == 4)
        return publish(work, directory)

    def post(route, **fields):
        return server.instance.request("POST", route, dict(scope, **fields))

    def send(op, text, thread=None, **fields):
        reply = post(project_chat.SEND_ROUTE, operation_id=op, thread_id=thread,
                     text=text, kind="design", base_revision=0, **fields)
        until(lambda: not server.execution.running)
        task = post(project_chat.HISTORY_ROUTE, operation_id=op)["turn"]
        if (task.get("activity") or {}).get("status") == "awaiting_answer":
            row = task["activity"]
            post(RESUME_ROUTE, **{k: row[k] for k in _OWNER}, operation_id=op+"-approve",
                 checkpoint_id=row["gds"]["checkpoint"]["id"], prompt="采纳简报")
            until(lambda: not server.execution.running)
            task = post(project_chat.HISTORY_ROUTE, operation_id=op)["turn"]
        for stage in ("task", "activity"):
            row = task.get(stage) or {}
            assert row.get("status") == "completed", (op, stage, row.get("status"), row.get("diagnostic"))
        return reply["turn"]["thread_id"]

    server.execution.adapters = {"opencode": respond}
    original = send("brief", "Create a game brief")
    item, = post(artifact_catalog.LIST_ROUTE)["artifacts"]
    send("draft", "Create GDD", original, previous_operation="brief", design_selection={"brief": item["version_id"]})
    other = send("early", "Prepare a game brief")
    return post, original, other, send


def note_case(server, post, root, original):
    from workbench import artifact_revisions, delivery_selection
    from workbench.intake import INTAKE_ROUTE

    directory = post(artifact_catalog.LIST_ROUTE)
    snapshot = next(i for i in directory["versions"] if i["thread_id"] == original)
    post(INTAKE_ROUTE, operation_id="note", base_revision=0, kind="chat", text="Unrelated project note.")
    source = {k: snapshot[k] for k in ("thread_id", "brief", "gdd")}
    copy = post(artifact_revisions.ROUTE, action="create", operation_id="copy",
                title="Copy after note", source=source)["thread_id"]
    for owner in (original, copy):
        drafts = post(project_chat.HISTORY_ROUTE, thread_id=owner)["guide_inputs"]["drafts"]
        tree = post(delivery_selection.READ, thread_id=owner)
        assert len(drafts) == 1 and drafts[0]["version_id"] == tree["root_id"]
        assert all(g["actual"] != "historical" for g in tree["gaps"])
        assert ("mechanics" in tree["pins"]) == (owner == original)
    report = harness(server, "versions-note", root/"profile", lambda *_: None,
                     script=Path(__file__).with_suffix(".cjs"), original=original, other=copy, note=True)
    print(json.dumps(report, ensure_ascii=False))


def legacy_case(server, post, root, original, counts):
    """Seed independent historical originals with no verified relationship, only in the test DB."""
    from workbench import artifact_revisions as revisions, delivery_selection

    directory = post(artifact_catalog.LIST_ROUTE)
    owner = next(i for i in directory["versions"] if i["thread_id"] == original)
    scope = (server.workspace.id, directory["project_id"])
    idle = counts["dispatches"]

    def archived(label, kinds):
        target = post(revisions.ROUTE, action="create", operation_id=label, title=label, source=None)["thread_id"]
        for kind in kinds:
            source = post(artifact_catalog.READ_ROUTE, version_id=owner[kind])["artifact"]
            with server.project_index().project_transaction("Harbor", scope[1]) as (db, project):
                body = dict(revisions._ref(source), operation_id=label+"-"+kind,
                            thread_id=target, markdown=source["markdown"])
                revisions.append_revision(db, scope, project, body, copying=True, local_brief=None)
        return target

    unlinked = archived("Unlinked", ("brief", "gdd"))
    orphan = archived("Archive", ("gdd",))
    report = harness(server, "legacy-editions", root/"profile", lambda *_: None,
                     script=Path(__file__).with_suffix(".cjs"), original=unlinked, other=orphan, legacy=True)
    copy = report.pop("copied")
    for thread in (unlinked, copy):
        draft, = post(project_chat.HISTORY_ROUTE, thread_id=thread)["guide_inputs"]["drafts"]
        pins = post(delivery_selection.READ, thread_id=thread)["pins"]
        if thread == unlinked:
            assert not draft["brief_verified"] and draft["stage_status"] == "needs_brief"
            assert "brief" not in pins
        else:
            assert draft["brief_verified"] and draft["stage_status"] == "ready"
            row = next(i for i in post(artifact_catalog.LIST_ROUTE)["versions"] if i["thread_id"] == copy)
            assert pins["brief"]["id"] == row["brief"]
            saved = post(artifact_catalog.READ_ROUTE, version_id=row["gdd"])["artifact"]["lineage"]
            assert not saved["sources"] and len(saved["reuses"]) == 1
            assert saved["reuses"][0]["source"]["version_id"] == row["brief"]
    assert counts["dispatches"] == idle
    print(json.dumps(dict(report, verified_link_invented=False, copy_dispatches=0), ensure_ascii=False))


def run(*, note=False, legacy=False):
    with TemporaryDirectory(dir=ROOT/"logs", prefix="working-versions-") as folder:
        root = Path(folder).resolve()
        (root/"private").mkdir()
        counts = Counter()
        with service(Workspace(root, uuid4().hex, root/"private/service.json"), counts) as server:
            post, original, other, send = prepare(server, counts)
            if legacy:
                return legacy_case(server, post, root, original, counts)
            if note:
                return note_case(server, post, root, original)
            before = post(artifact_catalog.LIST_ROUTE)
            seed = {i["thread_id"]: i for i in before["versions"]}
            assert seed[other]["brief"] and seed[other]["gdd"] is None and seed[original]["gdd"]
            idle = counts["dispatches"]

            def checkpoint(expect, acknowledge):
                expect("before-recheck", check_pairing=True)
                assert idle == counts["dispatches"], (idle, counts)
                acknowledge({"confirm_recheck": True})

            result = harness(server, "working-versions", root/"profile", checkpoint,
                             script=Path(__file__).with_suffix(".cjs"), original=original, other=other)
            until(lambda: not server.execution.running)
            after = post(artifact_catalog.LIST_ROUTE)
            rows = {i["thread_id"]: i for i in after["versions"]}
            copied, blank = result.pop("copied"), result.pop("blank")
            assert len(rows) == 4 and blank != copied
            assert rows[original]["brief"] == seed[original]["brief"]
            assert rows[original]["gdd_history"] == [seed[original]["gdd"]]
            assert rows[original]["gdd"] != seed[original]["gdd"]
            assert rows[blank]["brief"] is None and rows[blank]["gdd"] is None
            assert rows[other]["brief_history"] == [seed[other]["brief"]]
            assert len(rows[copied]["gdd_history"]) == 2 and not rows[copied]["brief_history"]
            owned = [i["native_name"] for i in after["artifacts"] if i["thread_id"] == copied]
            assert Counter(owned) == {"brief.md": 1, "gdd.md": 3}, owned
            for field in ("brief", "gdd"):
                origin = post(artifact_catalog.READ_ROUTE, version_id=seed[original][field])["artifact"]
                current = post(artifact_catalog.READ_ROUTE, version_id=rows[copied][field])["artifact"]
                assert current["version_id"] != origin["version_id"]
                assert current["markdown"] == origin["markdown"]
            # After the UI checks, exercise a new GDD without supplying a brief selector.
            send("draft-B", "Create GDD", other, previous_operation="early")
            current = post(project_chat.HISTORY_ROUTE, thread_id=other)["guide_inputs"]
            assert len(current["drafts"]) == 1 and current["drafts"][0]["brief_verified"]
            assert [i["version_id"] for i in current["briefs"]] == [rows[other]["brief"]]
            until(lambda: not server.execution.running)
            print(json.dumps(dict(result, editor_dispatches=0, explicit_GDD_used_edited_brief=True,
                                  live_provider_calls=0, isolated=True,
                                  exact_restoration=True), ensure_ascii=False))


if __name__ == "__main__":
    import sys
    run(note=sys.argv[1:] == ["--note"], legacy=sys.argv[1:] == ["--legacy"])
