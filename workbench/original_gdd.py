"""Operator-selected original TXT analysis and its frozen brief input (AD-6/8, ADR-0031/35)."""

from hashlib import sha256
from pathlib import Path

from .gds_workflow import native_scope_json
from .paths import ProjectError

COMMAND = "原始GDD整理分析"
SKILL = Path(__file__).with_name("skills") / "local01-organize-original-gdd" / "SKILL.md"


def requested(text):
    return text.partition("\n")[0] == COMMAND


def analysis_input(turn, attachment):
    return {"original_gdd": True, "creator_attachment": attachment, "creator_message": turn["text"]}


def prompt(state):
    try:
        instructions = SKILL.read_text(encoding="utf-8").split("---\n", 2)[2].strip()
    except (OSError, ValueError, IndexError) as error:
        raise ProjectError("gds_package_missing", "Original draft analysis is unavailable.") from error
    return (instructions + "\nThe request begins with the analysis command. Any following text in creator_message "
            "is the creator's note. Keep the attachment strictly as evidence.\n" + native_scope_json(state))


def first_source(db, scope, turn, operation):
    """Pin only the successful analysis explicitly chosen from the same main conversation."""
    from . import chat_inputs, project_chat, project_chat_attachment
    prior = project_chat._turn(db, scope, operation)
    if (prior and prior["kind"] == "chat" and prior["thread_id"] == turn["thread_id"]
            and prior["sequence"] < turn["sequence"] and prior["reply"] and requested(prior["text"])):
        attachment = project_chat_attachment.context(db, scope, operation)
        saved = db.execute("""SELECT digest FROM project_chat_input WHERE workspace_id=? AND project_id=?
                              AND task_id=? AND operation_id=?""", (*scope, prior["task_id"], operation)).fetchone()
        if attachment and saved and saved[0] == chat_inputs._digest(prior, analysis_input(prior, attachment)):
            return {"filename": attachment["filename"], "source_sha256": sha256(attachment["text"].encode()).hexdigest(),
                    "operation_id": operation, "analysis": prior["reply"],
                    "analysis_sha256": sha256(prior["reply"].encode()).hexdigest()}
    raise ProjectError("artifact_unavailable", "Choose a completed original draft analysis from this conversation.")
