"""Map workbench errors to HTTP statuses. ADR-0035."""

from http import HTTPStatus


def status_for(error):
    return {
        "observer_only": HTTPStatus.FORBIDDEN,
        "owner_unverified": HTTPStatus.FORBIDDEN,
        "access_expired": HTTPStatus.UNAUTHORIZED,
        "round_ended": HTTPStatus.UNAUTHORIZED,
        "unknown_project": HTTPStatus.NOT_FOUND,
        "project_removed": HTTPStatus.NOT_FOUND,
        "project_io": HTTPStatus.SERVICE_UNAVAILABLE,
        "browser_scope": HTTPStatus.FORBIDDEN,
        "restricted_request": HTTPStatus.FORBIDDEN,
        "unsafe_path": HTTPStatus.FORBIDDEN,
        "operation_conflict": HTTPStatus.CONFLICT,
        "review_changed": HTTPStatus.CONFLICT,
        "review_ineligible": HTTPStatus.CONFLICT,
        "option_changed": HTTPStatus.CONFLICT,
        "interview_changed": HTTPStatus.CONFLICT,
        "interview_active": HTTPStatus.CONFLICT,
        "interview_answer_required": HTTPStatus.CONFLICT,
        "interview_outcome_unknown": HTTPStatus.CONFLICT,
        "interview_source_changed": HTTPStatus.CONFLICT,
        "option_superseded": HTTPStatus.CONFLICT,
        "research_skipped": HTTPStatus.CONFLICT,
        "narrative_declined": HTTPStatus.CONFLICT,
        "suggestion_changed": HTTPStatus.CONFLICT,
        "project_changed": HTTPStatus.CONFLICT,
        "root_changed": HTTPStatus.CONFLICT,
        "session_mismatch": HTTPStatus.CONFLICT,
        "task_pending": HTTPStatus.CONFLICT,
        "unknown_task": HTTPStatus.NOT_FOUND,
        "unknown_chat_thread": HTTPStatus.NOT_FOUND,
        "unknown_execution_operation": HTTPStatus.NOT_FOUND,
        "unknown_option_operation": HTTPStatus.NOT_FOUND,
        "unknown_interview": HTTPStatus.NOT_FOUND,
        "unknown_prepared_review": HTTPStatus.NOT_FOUND,
        "unknown_confirmation": HTTPStatus.NOT_FOUND,
    }.get(error.code, HTTPStatus.BAD_REQUEST)
