"""Manual revisions are scoped, atomic drafts and cannot become GDS evidence (AD-6, ADR-0031, ADR-0035)."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier
from unittest.mock import patch

from workbench import artifact_revisions as revisions
from workbench.execution import EVENTS_ROUTE
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture


class RevisionTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start(ready=True)
        self.release("first")
        self.release("second")
        self.left, self.right = self.items()
        self.fields = self.edit(self.left)

    @staticmethod
    def edit(item, op="revise"):
        return {key: item[key] for key in ("filename", "version_id", "sha256")} | {
            "operation_id": op, "markdown": "# Draft\nFictional loop in two turns.\n",
        }

    def save(self, **fields):
        return self.request(revisions.ROUTE, **fields)["artifact"]

    def test_append_and_reopen_across_three_distinct_versions_without_native_writes(self):
        previous = self.items()
        result = self.save(**self.fields)
        self.assertEqual(result["status"], "draft")
        self.assertEqual(result["artifact_id"], self.left["artifact_id"])
        self.assertEqual(result["parent"], {key: self.left[key] for key in ("version_id", "filename", "sha256")})
        self.assertNotIn("markdown", result)
        self.assertEqual(self.save(**self.fields), result)
        self.assertEqual(self.original(result)["markdown"], self.fields["markdown"])
        before = self.items()
        self.assertCountEqual(before, [*previous, result])
        self.api.close()
        self.start(ready=True)
        self.assertEqual(before, self.items())
        self.assertEqual(len({item["version_id"] for item in before}), 3)
        for item in before:
            text = self.original(item)["markdown"]
            self.assertEqual(sha256(text.encode("utf-8")).hexdigest(), item["sha256"])
        changed = self.save(**self.edit(result, "another"), new_filename="Pinned.md")
        self.assertEqual(changed["parent"]["version_id"], result["version_id"])
        self.assertEqual(changed["filename"], "Pinned.md")
        self.assertEqual(changed["artifact_id"], result["artifact_id"])
        self.assertEqual(self.calls, [])

    def test_explicit_names_missing_targets_and_changed_replays_never_overwrite(self):
        for key in ("filename", "version_id", "sha256"):
            missing = self.fields.copy()
            del missing[key]
            with self.assertRaises(ProjectError) as error:
                self.save(**missing)
            self.assertEqual(error.exception.code, "artifact_target_required")
        for invalid in ({"filename": "wrong.md"}, {"sha256": "0" * 64}, {"version_id": "bad"},
                        {"new_filename": "../escape.md"}, {"new_filename": "A.exe"}, {"markdown": "\x00"},
                        {"markdown": "a" * 65537}, {"new_filename": " "}, {"markdown": ""}):
            with self.assertRaises(ProjectError):
                self.save(**(self.fields | invalid))
        with self.assertRaises(ProjectError):
            self.request(revisions.ROUTE, self.clock, **self.fields)
        for name in ("Brief.md", self.right["filename"].upper()):
            with self.assertRaises(ProjectError) as error:
                self.save(**self.fields, new_filename=name)
            self.assertEqual(error.exception.code, "artifact_name_conflict")
        self.assertEqual(len(self.items()), 2)
        saved = self.save(**self.fields, new_filename="One.md")
        with self.assertRaises(ProjectError) as error:
            self.save(**self.edit(self.right, "different"), new_filename="one.md")
        self.assertEqual(error.exception.code, "artifact_name_conflict")
        for request in (self.fields, self.edit(self.right), self.fields | {"markdown": "Different text."}):
            with self.assertRaises(ProjectError) as error:
                self.save(**request)
            self.assertEqual(error.exception.code, "operation_conflict")
        self.assertCountEqual(self.items(), [self.left, self.right, saved])

    def test_interrupted_commit_then_concurrent_replay_publishes_once(self):
        with patch.object(revisions, "_publish", side_effect=RuntimeError("Interrupted")):
            with self.assertRaisesRegex(RuntimeError, "Interrupted"):
                self.save(**self.fields)
        with patch.object(revisions, "_publish", return_value=None):
            with self.assertRaisesRegex(ProjectError, "publication"):
                self.save(**self.fields)
        self.assertEqual(self.items(), [self.left, self.right])
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [job.result(timeout=6) for job in [pool.submit(self.save, **self.fields) for _ in range(2)]]
        self.assertEqual(first, second)
        self.assertEqual(len(self.items()), 3)
        self.assertEqual(len(self.calls), 2)

    def test_independent_concurrent_revisions_keep_the_selected_parent_after_reopening(self):
        gate = Barrier(2)

        def revise(number):
            fields = self.edit(self.left, f"parallel-{number}")
            gate.wait(timeout=6)
            return self.save(**(fields | {"markdown": f"# Draft {number}"}))

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(revise, (1, 2))
        self.assertNotEqual(first["version_id"], second["version_id"])
        self.assertEqual(first["parent"], second["parent"])
        self.assertEqual(first["parent"]["version_id"], self.left["version_id"])
        self.api.close()
        self.start(ready=True)
        self.assertCountEqual(self.items(), [self.left, self.right, first, second])
        for number, item in enumerate((first, second), 1):
            self.assertEqual(self.original(item)["markdown"], f"# Draft {number}")
        self.assertEqual(self.calls, [])

    def test_published_revision_missing_body_is_reported_without_recreating_it(self):
        self.save(**self.fields)
        self.change("DELETE FROM artifact_revision WHERE operation_id='revise'")
        self.assertEqual(self.request()["unverified_count"], 1)
        with self.assertRaises(ProjectError) as error:
            self.save(**self.fields)
        self.assertEqual(error.exception.code, "artifact_unavailable")
        self.assertCountEqual(self.items(), [self.left, self.right])

    def test_tampered_parent_draft_or_publication_never_replays_as_valid(self):
        for index, change in enumerate((
            "UPDATE artifact_revision SET markdown='corrupt' WHERE operation_id=?",
            "UPDATE artifact_revision SET parent_id='unknown' WHERE operation_id=?",
            "UPDATE artifact_publication SET digest='corrupt' WHERE operation_id=?",
            "DELETE FROM artifact_publication WHERE operation_id=?",
        )):
            request = self.edit(self.left, f"edit-{index}")
            draft = self.save(**request)
            child = self.save(**self.edit(draft, f"child-{index}"))
            self.change(change, (request["operation_id"],))
            self.assertEqual(self.items(), [self.left, self.right])
            for stale in (draft, child):
                with self.assertRaises(ProjectError):
                    self.original(stale)
            with self.assertRaises(ProjectError):
                self.save(**request)

    def test_repeated_sidecar_and_ux_edits_retain_exact_gdd_without_rejoining_its_group(self):
        self.release("left", "gds-gdd", brief_version=self.left["version_id"])
        self.release("right", "gds-gdd", brief_version=self.right["version_id"])
        roots = {row["operation_id"]: row for row in self.items() if row["native_name"] == "gdd.md"}
        self.release("visual", "gds-ux", source_id=roots["left"]["design_id"])
        inputs = self.request(EVENTS_ROUTE)["design_inputs"]
        for op, name, owner in (("left", "epics.md", "left"), ("right", "decision-log.md", "right"),
                                ("visual", "EXPERIENCE.md", "left")):
            parent, = [item for item in self.items() if item["operation_id"] == op and item["native_name"] == name]
            original = parent
            before = self.original(original)["lineage"]
            for index in range(2):
                draft = self.save(**self.edit(parent, f"edit-{op}-{index}"))
                detail = self.original(draft)
                lineage = detail["lineage"]
                self.assertEqual(detail["status"], "draft")
                self.assertIsNone(lineage["group_id"])
                self.assertEqual(lineage["gdd_version_id"], roots[owner]["version_id"])
                self.assertEqual([item["version_id"] for item in lineage["sources"]], [parent["version_id"]])
                self.assertEqual([item["version_id"] for item in lineage["members"]], [draft["version_id"]])
                self.assertIsNone(lineage["members"][0]["group_id"])
                self.assertNotIn("design_id", detail)
                parent = draft
            self.assertEqual(self.original(original)["lineage"], before)
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], inputs)

    def test_unverified_ancestor_projects_onto_old_and_new_drafts_without_mutating_receipts(self):
        old = self.save(**self.fields)
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            digest, = db.execute("SELECT digest FROM artifact_publication").fetchone()
        self.change("UPDATE executor_parent_result SET payload=json_remove(payload, '$.source_contract', "
                    "'$.lineage_version') WHERE result_id=?", (self.left["result_id"],))
        self.change("DELETE FROM artifact_group WHERE result_id=?", (self.left["result_id"],))
        self.assertEqual(self.save(**self.fields)["origin_status"], "unverified")
        self.assertNotIn("origin_status", self.original(self.right))
        child = self.save(**self.edit(old, "legacy-child"))
        self.assertEqual(child["origin_status"], "unverified")
        versions = {item["version_id"]: item for item in self.items()}
        for row in (old, child):
            item = versions[row["version_id"]]
            self.assertEqual(item["origin_status"], "unverified")
            detail = self.original(item)
            self.assertEqual(detail["origin_status"], "unverified")
            self.assertEqual(detail["status"], "draft")
            self.assertIsNone(detail["lineage"]["gdd_version_id"])
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            prior, = db.execute("SELECT digest FROM artifact_publication WHERE operation_id='revise'").fetchone()
        self.assertEqual(prior, digest)

    def test_gdd_updates_one_edition_per_thread_and_rejects_stale_writers(self):
        from workbench import delivery_match, delivery_selection, project_chat
        self.release("gdd", "gds-gdd", brief_version=self.left["version_id"])
        root = next(i for i in self.items() if i["native_name"] == "gdd.md")
        scope = self.workspace.id, self.harbor["id"]
        first, second = "a" * 32, "b" * 32
        with self.index.project_transaction("Harbor", scope[1]) as (db, _):
            project_chat._initialize(db)
            for thread in (first, second):
                db.execute("INSERT INTO project_chat_thread (workspace_id, project_id, thread_id) VALUES (?,?,?)",
                           (*scope, thread))
            delivery_selection.record(db, scope, delivery_selection.active(db, scope), "pin", "test",
                                      {"root_id": root["version_id"], "pins": {}})
            # ADR-0055. Only an actual thread publication may be edited. Legacy adoption is forbidden.
            for item in (self.left, root):
                db.execute("""INSERT INTO project_chat_turn(workspace_id,project_id,thread_id,task_id,
                           operation_id,source_id,kind) VALUES(?,?,?,?,?,-1,'design')""",
                           (*scope, first, item["task_id"], item["operation_id"]))
        one = dict(self.edit(root), thread_id=first)
        saved = self.save(**one)
        self.assertEqual(saved["filename"], root["filename"])
        self.assertEqual(saved["thread_id"], first)
        version = next(v for v in self.request()["versions"] if v["thread_id"] == first)
        self.assertEqual(version["gdd"], saved["version_id"])
        with self.index.project_observation("Harbor", scope[1]) as (db, *_):
            old = delivery_selection._read(db, scope, operation="pin")
            self.assertEqual(old["root_id"], root["version_id"])
        with self.assertRaises(ProjectError) as stale:
            self.save(**dict(one, operation_id="stale"))
        self.assertEqual(stale.exception.code, "artifact_changed")
        with self.assertRaises(ProjectError) as foreign:
            self.save(**self.edit(saved, "other"), thread_id="f" * 32)
        self.assertEqual(foreign.exception.code, "unknown_chat_thread")
        create = dict(self.edit(saved, "branch"), thread_id=second, markdown="Independent design")
        for choice in ({}, {"confirm_new_version": False}, {"confirm_new_version": 1}, {"confirm_new_version": True}):
            with self.assertRaises(ProjectError):
                self.save(**create, **choice)
        with self.assertRaises(ProjectError):
            self.save(**self.edit(saved, "rename"), new_filename="Other.md")
        self.assertEqual(len([i for i in self.items() if i["native_name"] == "gdd.md"]), 2)
        copy = dict(action="create", title="New branch", operation_id="copy",
                    source=dict(thread_id=first, brief=self.left["version_id"], gdd=saved["version_id"]))
        second = self.request(revisions.ROUTE, **copy)["thread_id"]
        self.assertEqual(self.request(revisions.ROUTE, **copy)["thread_id"], second)
        detached = next(i for i in self.items() if i["thread_id"] == second and i["native_name"] == "gdd.md")
        self.assertEqual(detached["copy_brief"], next(i["version_id"] for i in self.items()
                         if i["thread_id"] == second and i["native_name"] == "brief.md"))
        revise = dict(self.edit(detached, "branch"), thread_id=second, markdown="Independent design")
        branch = self.save(**revise)
        self.assertEqual(self.save(**revise), branch)
        self.assertEqual(branch["thread_id"], second)
        self.assertNotEqual(branch["filename"], saved["filename"])
        with self.assertRaises(ProjectError) as occupied:
            self.save(**self.edit(saved, "conflict"), thread_id=second)
        self.assertEqual(occupied.exception.code, "artifact_read_only")
        latest = self.save(**dict(self.edit(saved, "again"), thread_id=first, markdown="Updated original"))
        self.assertEqual(latest["filename"], root["filename"])
        self.api.close()
        self.start(ready=True)
        self.assertEqual(self.save(**one), saved)
        self.assertEqual(self.original(branch)["markdown"], "Independent design")
        self.assertEqual(self.original(saved)["markdown"], one["markdown"])
        self.assertEqual(self.original(latest)["markdown"], "Updated original")
        entries = [i for i in self.items() if i["native_name"] == "gdd.md"]
        heads = {i["edition_id"]: i["edition_head"] for i in entries}
        self.assertEqual(heads, {root["version_id"]: latest["version_id"], detached["version_id"]: branch["version_id"]})
        with self.index.project_observation("Harbor", scope[1]) as (db, project, path, _):
            view, _ = delivery_match.evaluate(db, scope, project, path, None, {})
            self.assertCountEqual([i["version_id"] for i in view["roots"]], heads.values())
        inputs = self.request(EVENTS_ROUTE)["design_inputs"]
        self.assertCountEqual([i["thread_id"] for i in inputs if not i.get("edit_blocked")], [first, second])

    def test_reopen_orders_equal_revision_gdd_edits_by_commit_not_version_hash(self):
        from workbench.gds_sources import _source_id
        self.release("gdd", "gds-gdd", brief_version=self.left["version_id"])
        root = next(i for i in self.items() if i["native_name"] == "gdd.md")
        scope = (self.request()["workspace_id"], self.harbor["id"])
        # Force descending hashes so an index scan cannot accidentally satisfy the assertion.
        parent = root
        saved = []
        for number in range(3):
            body = self.edit(parent)
            body["markdown"] += f"Revision {number}"
            fingerprint = revisions._fingerprint(scope, parent, None, revisions._text_digest(body["markdown"]), "")
            for i in range(256):
                body["operation_id"] = f"save-{number}-{i}"
                key = revisions._digest([*scope, body["operation_id"], fingerprint])
                if key[0] in ("cdef", "789a", "0123")[number]:
                    break
            else:
                self.fail("Could not construct a descending version hash")
            parent = self.save(**body)
            self.assertEqual(parent["version_id"], key)
            saved.append(parent)
        self.assertGreater(saved[0]["version_id"], saved[-1]["version_id"])
        self.api.close()
        self.start(ready=True)
        choices = self.request(EVENTS_ROUTE)["design_inputs"]
        self.assertEqual([v["id"] for v in choices[1:]],
                         [_source_id(scope[1], "generated", v["version_id"]) for v in saved])
        self.assertTrue(self.original(saved[-1])["markdown"].endswith("Revision 2"))

    def test_revising_a_gdd_preserves_the_original_design_source_and_sidecars(self):
        self.release("gdd", "gds-gdd", brief_version=self.left["version_id"])
        original = next(item for item in self.items() if item["native_name"] == "gdd.md")
        inputs = self.request(EVENTS_ROUTE)["design_inputs"]
        draft = self.save(**self.edit(original))
        current = self.request(EVENTS_ROUTE)["design_inputs"]
        self.assertEqual(current[:1], [dict(inputs[0], edit_blocked=True)])
        self.assertEqual(draft["filename"], original["filename"])
        self.assertEqual(len(current), 2)
        self.assertNotEqual(current[0]["id"], current[1]["id"])
        self.assertEqual(draft["publication"], "manual")
        self.assertNotEqual(draft["version_id"], original["version_id"])
        from workbench.tests.gds_publication_fixture import DRAFT_BODY
        self.assertEqual(self.original(original)["markdown"], "# gdd.md\nFictional design\n" + DRAFT_BODY)
        self.assertEqual(len(inputs), 1)
