"""SQLite database initialization, health checks, and MindCompiler persistence."""

import json
import logging
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.compiler.base import CompilationOutput
from app.compiler.validator import validate_specification_set
from app.exceptions import AppError
from app.schemas.compiler import (
    AmbiguityItem,
    ApprovalState,
    CompiledSpecification,
    CompileSummary,
    ConflictItem,
    ExperimentSpecificationsResponse,
    SpecificationUpdate,
)
from app.schemas.experiment import ExperimentCreate, ExperimentMetadata
from app.storage.migrations import apply_migrations

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_connection(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    """Yield a managed SQLite connection with commit/rollback semantics."""
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database(db_path: Path) -> int:
    """Initialize or migrate SQLite tables safely and return the current schema version."""
    with get_connection(db_path) as conn:
        version = apply_migrations(conn)
    from app.storage.test_suites_db import sync_curated_datasets

    sync_curated_datasets(db_path)
    logger.info("SQLite ready at %s (schema_version=%d)", db_path, version)
    return version


def check_database_health(db_path: Path) -> tuple[bool, int | None, str | None]:
    """Verify SQLite connectivity and schema availability."""
    try:
        with get_connection(db_path) as conn:
            conn.execute("SELECT 1").fetchone()
            row = conn.execute(
                "SELECT schema_version FROM schema_meta WHERE id = 1"
            ).fetchone()
            version = int(row["schema_version"]) if row is not None else None
            return True, version, None
    except sqlite3.Error as exc:
        logger.error("SQLite health check failed: %s", exc)
        return False, None, str(exc)


def list_experiments(db_path: Path, limit: int = 50) -> list[ExperimentMetadata]:
    """Fetch stored experiment metadata records ordered by newest first."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, description, target_domain, status, operating_mode, created_at, updated_at
            FROM experiments
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [ExperimentMetadata(**dict(row)) for row in rows]


def _ensure_experiment_exists(conn: sqlite3.Connection, experiment_id: str) -> None:
    row = conn.execute(
        "SELECT id FROM experiments WHERE id = ?",
        (experiment_id,),
    ).fetchone()
    if row is None:
        raise AppError(
            code="EXPERIMENT_NOT_FOUND",
            message=f"Experiment '{experiment_id}' does not exist.",
            status_code=404,
        )


def create_experiment_metadata(
    db_path: Path, payload: ExperimentCreate, operating_mode: str
) -> ExperimentMetadata:
    """Persist a new draft experiment metadata record in SQLite."""
    now = _utc_now_iso()
    record_id = f"exp_{uuid4().hex[:12]}"
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO experiments (
                id, name, description, target_domain, status, operating_mode, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?)
            """,
            (
                record_id,
                payload.name,
                payload.description,
                payload.target_domain,
                operating_mode,
                now,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT id, name, description, target_domain, status, operating_mode, created_at, updated_at
            FROM experiments
            WHERE id = ?
            """,
            (record_id,),
        ).fetchone()
    return ExperimentMetadata(**dict(row))


def _row_to_spec(row: sqlite3.Row) -> CompiledSpecification:
    target_val = json.loads(row["target_value_json"]) if row["target_value_json"] is not None else None
    return CompiledSpecification(
        id=row["id"],
        experiment_id=row["experiment_id"],
        compilation_id=row["compilation_id"],
        original_text=row["original_text"],
        source_excerpt=row["source_excerpt"],
        source_start=int(row["source_start"]),
        source_end=int(row["source_end"]),
        normalized_description=row["normalized_description"],
        category=row["category"],
        evaluation_method=row["evaluation_method"],
        operator=row["operator"],
        target_value=target_val,
        target_max_value=row["target_max_value"],
        unit=row["unit"],
        required_languages=json.loads(row["required_languages_json"]),
        required_format=row["required_format"],
        exclusivity=bool(row["exclusivity"]),
        negated=bool(row["negated"]),
        scope_hint=row["scope_hint"],
        constraint_type=row["constraint_type"],
        evaluation_weight=row["evaluation_weight"],
        dependencies=json.loads(row["dependencies_json"]),
        missing_information=json.loads(row["missing_information_json"]),
        compilation_status=row["compilation_status"],
        review_status=row["review_status"],
        explanation=row["explanation"],
        is_executable_candidate=bool(row["is_executable_candidate"]),
        revision=int(row["revision"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _insert_specifications(
    conn: sqlite3.Connection, specs: list[CompiledSpecification]
) -> None:
    for idx, spec in enumerate(specs):
        conn.execute(
            """
            INSERT INTO specifications (
                id, experiment_id, compilation_id, position_index, original_text, source_excerpt,
                source_start, source_end, normalized_description, category, evaluation_method,
                operator, target_value_json, target_max_value, unit, required_languages_json,
                required_format, exclusivity, negated, scope_hint, constraint_type,
                evaluation_weight, dependencies_json, missing_information_json,
                compilation_status, review_status, explanation, is_executable_candidate,
                revision, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                spec.id,
                spec.experiment_id,
                spec.compilation_id,
                idx,
                spec.original_text,
                spec.source_excerpt,
                spec.source_start,
                spec.source_end,
                spec.normalized_description,
                spec.category,
                spec.evaluation_method,
                spec.operator,
                json.dumps(spec.target_value) if spec.target_value is not None else None,
                spec.target_max_value,
                spec.unit,
                json.dumps(spec.required_languages),
                spec.required_format,
                int(spec.exclusivity),
                int(spec.negated),
                spec.scope_hint,
                spec.constraint_type,
                spec.evaluation_weight,
                json.dumps(spec.dependencies),
                json.dumps(spec.missing_information),
                spec.compilation_status,
                spec.review_status,
                spec.explanation,
                int(spec.is_executable_candidate),
                spec.revision,
                spec.created_at.isoformat(),
                spec.updated_at.isoformat(),
            ),
        )


def _replace_diagnostics(
    conn: sqlite3.Connection,
    experiment_id: str,
    compilation_id: str,
    ambiguities: list[AmbiguityItem],
    conflicts: list[ConflictItem],
) -> None:
    conn.execute(
        "DELETE FROM specification_ambiguities WHERE compilation_id = ?",
        (compilation_id,),
    )
    conn.execute(
        "DELETE FROM specification_conflicts WHERE compilation_id = ?",
        (compilation_id,),
    )
    for amb in ambiguities:
        conn.execute(
            """
            INSERT INTO specification_ambiguities (
                id, experiment_id, compilation_id, specification_id, original_statement,
                category, reason, missing_information_json, clarification_question,
                suggested_interpretation, resolved
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                amb.id,
                experiment_id,
                compilation_id,
                amb.specification_id,
                amb.original_statement,
                amb.category,
                amb.reason,
                json.dumps(amb.missing_information),
                amb.clarification_question,
                amb.suggested_interpretation,
                int(amb.resolved),
            ),
        )
    for conflict in conflicts:
        conn.execute(
            """
            INSERT INTO specification_conflicts (
                id, experiment_id, compilation_id, specification_ids_json, metric_or_scope,
                explanation, severity, suggested_resolution, resolved
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conflict.id,
                experiment_id,
                compilation_id,
                json.dumps(conflict.specification_ids),
                conflict.metric_or_scope,
                conflict.explanation,
                conflict.severity,
                conflict.suggested_resolution,
                int(conflict.resolved),
            ),
        )


def _load_latest_compilation(
    conn: sqlite3.Connection, experiment_id: str
) -> ExperimentSpecificationsResponse:
    _ensure_experiment_exists(conn, experiment_id)
    comp = conn.execute(
        """
        SELECT * FROM compilations
        WHERE experiment_id = ?
        ORDER BY created_at DESC, rowid DESC
        LIMIT 1
        """,
        (experiment_id,),
    ).fetchone()

    if comp is None:
        return ExperimentSpecificationsResponse(
            experiment_id=experiment_id,
            approval_status="uncompiled",
            summary=CompileSummary(
                extracted_count=0,
                needs_clarification_count=0,
                needs_supporting_data_count=0,
                conflict_count=0,
                unsupported_count=0,
                ready_for_review_count=0,
                approved_count=0,
                can_approve=False,
            ),
        )

    spec_rows = conn.execute(
        """
        SELECT * FROM specifications
        WHERE compilation_id = ?
        ORDER BY position_index ASC
        """,
        (comp["id"],),
    ).fetchall()
    specs = [_row_to_spec(row) for row in spec_rows]

    # Recompute exact summary/diagnostics deterministically from persisted records
    (
        recomputed_specs,
        ambiguities,
        conflicts,
        summary,
        blocking_reasons,
        computed_approval,
    ) = validate_specification_set(
        specs,
        preserve_approved=(comp["approval_status"] == "approved"),
        has_ground_truth_dataset=bool(comp["has_ground_truth_dataset"]),
        has_multilingual_dataset=bool(comp["has_multilingual_dataset"]),
    )

    approval_status: ApprovalState = (
        "approved" if comp["approval_status"] == "approved" and summary.can_approve else computed_approval
    )

    return ExperimentSpecificationsResponse(
        experiment_id=experiment_id,
        latest_compilation_id=comp["id"],
        compiler_engine=comp["compiler_engine"],
        raw_input=comp["raw_input"],
        compiled_at=datetime.fromisoformat(comp["created_at"]),
        approval_status=approval_status,
        approved_at=(
            datetime.fromisoformat(comp["approved_at"])
            if comp["approved_at"] and approval_status == "approved"
            else None
        ),
        revision=int(comp["revision"]),
        summary=summary,
        specifications=recomputed_specs,
        ambiguities=ambiguities,
        conflicts=conflicts,
        blocking_reasons=blocking_reasons,
    )


def save_compilation_result(
    db_path: Path,
    *,
    experiment_id: str,
    compilation_id: str,
    raw_input: str,
    has_ground_truth_dataset: bool,
    has_multilingual_dataset: bool,
    output: CompilationOutput,
) -> ExperimentSpecificationsResponse:
    """Persist a new MindCompiler compilation run and its specs for an experiment."""
    now = _utc_now_iso()
    approval_status: ApprovalState = (
        "ready_for_approval" if output.summary.can_approve else "blocked"
    )
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        conn.execute(
            """
            INSERT INTO compilations (
                id, experiment_id, compiler_engine, raw_input,
                has_ground_truth_dataset, has_multilingual_dataset,
                approval_status, approved_at, reviewer_note, revision, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, 1, ?, ?)
            """,
            (
                compilation_id,
                experiment_id,
                output.compiler_engine,
                raw_input,
                int(has_ground_truth_dataset),
                int(has_multilingual_dataset),
                approval_status,
                now,
                now,
            ),
        )
        _insert_specifications(conn, output.specifications)
        _replace_diagnostics(
            conn,
            experiment_id,
            compilation_id,
            output.ambiguities,
            output.conflicts,
        )
        return _load_latest_compilation(conn, experiment_id)


def get_experiment_specifications(
    db_path: Path, experiment_id: str
) -> ExperimentSpecificationsResponse:
    """Retrieve the latest compiled specifications and review state for an experiment."""
    with get_connection(db_path) as conn:
        return _load_latest_compilation(conn, experiment_id)


def update_specification(
    db_path: Path, specification_id: str, patch: SpecificationUpdate
) -> ExperimentSpecificationsResponse:
    """Edit a compiled specification, invalidate any prior approval, and revalidate."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        target_row = conn.execute(
            "SELECT * FROM specifications WHERE id = ?",
            (specification_id,),
        ).fetchone()
        if target_row is None:
            raise AppError(
                code="SPECIFICATION_NOT_FOUND",
                message=f"Specification '{specification_id}' does not exist.",
                status_code=404,
            )

        compilation_id = target_row["compilation_id"]
        experiment_id = target_row["experiment_id"]
        comp_row = conn.execute(
            "SELECT * FROM compilations WHERE id = ?",
            (compilation_id,),
        ).fetchone()
        if comp_row is None:
            raise AppError(
                code="COMPILATION_NOT_FOUND",
                message="Parent compilation record is missing.",
                status_code=404,
            )

        spec_rows = conn.execute(
            """
            SELECT * FROM specifications
            WHERE compilation_id = ?
            ORDER BY position_index ASC
            """,
            (compilation_id,),
        ).fetchall()

        updated_list: list[CompiledSpecification] = []
        for row in spec_rows:
            spec = _row_to_spec(row)
            if spec.id == specification_id:
                changes = patch.model_dump(exclude_unset=True, exclude={"clear_target"})
                if patch.clear_target:
                    changes["target_value"] = None
                    changes["target_max_value"] = None
                changes["revision"] = spec.revision + 1
                changes["updated_at"] = datetime.now(timezone.utc)
                spec = spec.model_copy(update=changes)
            # Invalidate prior approval across the specification set when edited
            if spec.review_status == "approved":
                spec = spec.model_copy(update={"review_status": "ready_for_review"})
            updated_list.append(spec)

        (
            validated_specs,
            ambiguities,
            conflicts,
            summary,
            _,
            approval_status,
        ) = validate_specification_set(
            updated_list,
            preserve_approved=False,
            has_ground_truth_dataset=bool(comp_row["has_ground_truth_dataset"]),
            has_multilingual_dataset=bool(comp_row["has_multilingual_dataset"]),
        )

        # Persist updated specs & diagnostics atomically
        conn.execute(
            "DELETE FROM specifications WHERE compilation_id = ?",
            (compilation_id,),
        )
        _insert_specifications(conn, validated_specs)
        _replace_diagnostics(
            conn, experiment_id, compilation_id, ambiguities, conflicts
        )
        conn.execute(
            """
            UPDATE compilations
            SET approval_status = ?, approved_at = NULL, revision = revision + 1, updated_at = ?
            WHERE id = ?
            """,
            (approval_status, now, compilation_id),
        )
        return _load_latest_compilation(conn, experiment_id)


def delete_specification(
    db_path: Path, specification_id: str
) -> ExperimentSpecificationsResponse:
    """Remove a specification from its compilation, invalidate approval, and revalidate."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        target_row = conn.execute(
            "SELECT experiment_id, compilation_id FROM specifications WHERE id = ?",
            (specification_id,),
        ).fetchone()
        if target_row is None:
            raise AppError(
                code="SPECIFICATION_NOT_FOUND",
                message=f"Specification '{specification_id}' does not exist.",
                status_code=404,
            )

        experiment_id = target_row["experiment_id"]
        compilation_id = target_row["compilation_id"]
        comp_row = conn.execute(
            "SELECT * FROM compilations WHERE id = ?",
            (compilation_id,),
        ).fetchone()

        conn.execute("DELETE FROM specifications WHERE id = ?", (specification_id,))

        remaining_rows = conn.execute(
            """
            SELECT * FROM specifications
            WHERE compilation_id = ?
            ORDER BY position_index ASC
            """,
            (compilation_id,),
        ).fetchall()
        remaining = [_row_to_spec(row) for row in remaining_rows]
        for spec in remaining:
            if spec.review_status == "approved":
                spec.review_status = "ready_for_review"

        (
            validated_specs,
            ambiguities,
            conflicts,
            _,
            _,
            approval_status,
        ) = validate_specification_set(
            remaining,
            preserve_approved=False,
            has_ground_truth_dataset=bool(comp_row["has_ground_truth_dataset"]),
            has_multilingual_dataset=bool(comp_row["has_multilingual_dataset"]),
        )

        conn.execute(
            "DELETE FROM specifications WHERE compilation_id = ?",
            (compilation_id,),
        )
        _insert_specifications(conn, validated_specs)
        _replace_diagnostics(
            conn, experiment_id, compilation_id, ambiguities, conflicts
        )
        conn.execute(
            """
            UPDATE compilations
            SET approval_status = ?, approved_at = NULL, revision = revision + 1, updated_at = ?
            WHERE id = ?
            """,
            (approval_status, now, compilation_id),
        )
        return _load_latest_compilation(conn, experiment_id)


def revalidate_experiment_specifications(
    db_path: Path, experiment_id: str
) -> ExperimentSpecificationsResponse:
    """Revalidate the current specification set for an experiment and persist statuses."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        comp_row = conn.execute(
            """
            SELECT * FROM compilations
            WHERE experiment_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (experiment_id,),
        ).fetchone()
        if comp_row is None:
            raise AppError(
                code="NO_COMPILATION_FOUND",
                message="No compiled specifications exist for this experiment yet.",
                status_code=404,
            )

        compilation_id = comp_row["id"]
        spec_rows = conn.execute(
            """
            SELECT * FROM specifications
            WHERE compilation_id = ?
            ORDER BY position_index ASC
            """,
            (compilation_id,),
        ).fetchall()
        specs = [_row_to_spec(row) for row in spec_rows]

        (
            validated_specs,
            ambiguities,
            conflicts,
            _,
            _,
            approval_status,
        ) = validate_specification_set(
            specs,
            preserve_approved=(comp_row["approval_status"] == "approved"),
            has_ground_truth_dataset=bool(comp_row["has_ground_truth_dataset"]),
            has_multilingual_dataset=bool(comp_row["has_multilingual_dataset"]),
        )

        conn.execute(
            "DELETE FROM specifications WHERE compilation_id = ?",
            (compilation_id,),
        )
        _insert_specifications(conn, validated_specs)
        _replace_diagnostics(
            conn, experiment_id, compilation_id, ambiguities, conflicts
        )
        conn.execute(
            """
            UPDATE compilations
            SET approval_status = ?, updated_at = ?
            WHERE id = ?
            """,
            (approval_status, now, compilation_id),
        )
        return _load_latest_compilation(conn, experiment_id)


def approve_experiment_specifications(
    db_path: Path, experiment_id: str, reviewer_note: str | None = None
) -> ExperimentSpecificationsResponse:
    """Approve the reviewed specification set if no blocking issues remain."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        comp_row = conn.execute(
            """
            SELECT * FROM compilations
            WHERE experiment_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (experiment_id,),
        ).fetchone()
        if comp_row is None:
            raise AppError(
                code="NO_COMPILATION_FOUND",
                message="Compile requirements before attempting approval.",
                status_code=404,
            )

        compilation_id = comp_row["id"]
        spec_rows = conn.execute(
            """
            SELECT * FROM specifications
            WHERE compilation_id = ?
            ORDER BY position_index ASC
            """,
            (compilation_id,),
        ).fetchall()
        specs = [_row_to_spec(row) for row in spec_rows]

        (
            validated_specs,
            ambiguities,
            conflicts,
            summary,
            blocking_reasons,
            _,
        ) = validate_specification_set(
            specs,
            preserve_approved=False,
            has_ground_truth_dataset=bool(comp_row["has_ground_truth_dataset"]),
            has_multilingual_dataset=bool(comp_row["has_multilingual_dataset"]),
        )

        if not summary.can_approve:
            raise AppError(
                code="APPROVAL_BLOCKED",
                message="Specification set cannot be approved while blocking validation issues remain.",
                status_code=409,
                details={"blocking_reasons": blocking_reasons},
            )

        approved_dt = datetime.now(timezone.utc)
        approved_specs = [
            spec.model_copy(
                update={"review_status": "approved", "updated_at": approved_dt}
            )
            for spec in validated_specs
        ]

        conn.execute(
            "DELETE FROM specifications WHERE compilation_id = ?",
            (compilation_id,),
        )
        _insert_specifications(conn, approved_specs)
        _replace_diagnostics(
            conn, experiment_id, compilation_id, ambiguities, conflicts
        )
        conn.execute(
            """
            UPDATE compilations
            SET approval_status = 'approved', approved_at = ?, reviewer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (now, reviewer_note, now, compilation_id),
        )
        return _load_latest_compilation(conn, experiment_id)
