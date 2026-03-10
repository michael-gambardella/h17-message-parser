"""
storage/repository.py — PostgreSQL repository for HL7 message persistence.

Implements the Repository pattern: callers interact with a typed Python API
and are shielded from SQL details.  All database access goes through
SQLAlchemy sessions; each public method opens and closes its own session
(Unit of Work per call) for simplicity and correctness.

For bulk ingestion or transactional batching, callers can supply an external
:class:`sqlalchemy.orm.Session` via the optional ``session`` parameter on
:meth:`save`.

Usage::

    repo = HL7MessageRepository("postgresql://user:pass@host:5432/hl7db")
    repo.create_tables()    # idempotent — safe to call on every startup

    record = repo.save(message, handler_result)
    print(record.processing_status)  # "success"

    records = repo.get_by_type("ADT", limit=20)
"""

from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ..models.hl7_message import HandlerResult, HL7Message
from .models import Base, HL7MessageRecord

logger = logging.getLogger(__name__)


class HL7MessageRepository:
    """
    PostgreSQL-backed repository for HL7 message audit records.

    Args:
        database_url: SQLAlchemy connection string.
                      Example: ``"postgresql://hl7user:hl7pass@localhost:5432/hl7db"``
                      Can also be provided via the ``DATABASE_URL`` environment
                      variable and read by the caller before instantiation.
        echo_sql:     If True, SQLAlchemy logs all generated SQL.  Useful for
                      debugging; default False.
    """

    def __init__(self, database_url: str, *, echo_sql: bool = False) -> None:
        self._engine = create_engine(
            database_url,
            pool_pre_ping=True,   # validate connections before use
            echo=echo_sql,
        )

    # ── Schema management ──────────────────────────────────────────────────────

    def create_tables(self) -> None:
        """
        Create all ORM-mapped tables if they do not already exist.

        Idempotent — safe to call on every application startup.
        For production deployments prefer Alembic migrations over this method.
        """
        Base.metadata.create_all(self._engine)
        logger.info("HL7 database schema verified / created.")

    # ── Write operations ───────────────────────────────────────────────────────

    def save(
        self,
        message: HL7Message,
        result: HandlerResult,
        *,
        session: Optional[Session] = None,
    ) -> HL7MessageRecord:
        """
        Persist a processed HL7 message and its handler result.

        If a record with the same ``message_id`` already exists, it is
        replaced (upsert semantics).  A WARNING is logged so operators can
        detect duplicate message IDs from sending systems.

        Args:
            message: The original parsed :class:`~hl7_router.models.HL7Message`.
            result:  The :class:`~hl7_router.models.HandlerResult` from the
                     routing layer.
            session: Optional external SQLAlchemy session for caller-managed
                     transactions.  When None (default), the repository opens
                     its own session.

        Returns:
            The persisted :class:`HL7MessageRecord` ORM instance.
        """
        record = HL7MessageRecord(
            message_id=message.message_id,
            message_type=message.message_type.value,
            message_event=message.message_event,
            sending_application=message.sending_application or None,
            sending_facility=message.sending_facility or None,
            receiving_application=message.receiving_application or None,
            receiving_facility=message.receiving_facility or None,
            message_datetime=message.timestamp,
            hl7_version=message.version or None,
            raw_message=message.raw,
            parsed_payload=result.payload,
            handler_name=result.handler_name,
            processing_status=result.status,
            error_message=result.error_message,
            processed_at=result.processed_at,
        )

        if session is not None:
            return self._upsert(session, record)

        with Session(self._engine) as own_session:
            return self._upsert(own_session, record)

    def _upsert(self, session: Session, record: HL7MessageRecord) -> HL7MessageRecord:
        """Delete any existing row with the same PK, then insert the new record."""
        existing = session.get(HL7MessageRecord, record.message_id)
        if existing:
            logger.warning(
                "Duplicate message_id %r — overwriting existing record.",
                record.message_id,
            )
            session.delete(existing)
            session.flush()

        session.add(record)
        session.commit()
        session.refresh(record)

        logger.info(
            "Saved HL7MessageRecord id=%r status=%r.",
            record.message_id,
            record.processing_status,
        )
        return record

    # ── Read operations ────────────────────────────────────────────────────────

    def get_by_id(self, message_id: str) -> Optional[HL7MessageRecord]:
        """
        Retrieve a single message record by its control ID.

        Args:
            message_id: The MSH-10 message control ID.

        Returns:
            The matching :class:`HL7MessageRecord`, or ``None`` if not found.
        """
        with Session(self._engine) as session:
            return session.get(HL7MessageRecord, message_id)

    def get_by_type(
        self,
        message_type: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[HL7MessageRecord]:
        """
        Retrieve messages by type, ordered by creation time (newest first).

        Args:
            message_type: Case-insensitive type string, e.g. ``"ADT"``.
            limit:        Maximum number of rows to return (default 100).
            offset:       Row offset for pagination (default 0).

        Returns:
            List of :class:`HL7MessageRecord` objects.
        """
        with Session(self._engine) as session:
            stmt = (
                select(HL7MessageRecord)
                .where(
                    HL7MessageRecord.message_type == message_type.upper()
                )
                .order_by(HL7MessageRecord.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return list(session.scalars(stmt))

    def get_recent(self, limit: int = 50) -> list[HL7MessageRecord]:
        """
        Return the *limit* most recently inserted records across all types.

        Args:
            limit: Maximum rows to return (default 50).

        Returns:
            List of :class:`HL7MessageRecord` objects.
        """
        with Session(self._engine) as session:
            stmt = (
                select(HL7MessageRecord)
                .order_by(HL7MessageRecord.created_at.desc())
                .limit(limit)
            )
            return list(session.scalars(stmt))

    def get_errors(self, limit: int = 50) -> list[HL7MessageRecord]:
        """
        Return recently failed or skipped messages for operational triage.

        Args:
            limit: Maximum rows to return (default 50).

        Returns:
            List of :class:`HL7MessageRecord` objects with non-success status.
        """
        with Session(self._engine) as session:
            stmt = (
                select(HL7MessageRecord)
                .where(HL7MessageRecord.processing_status != "success")
                .order_by(HL7MessageRecord.created_at.desc())
                .limit(limit)
            )
            return list(session.scalars(stmt))
