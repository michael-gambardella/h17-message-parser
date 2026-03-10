"""
storage/models.py — SQLAlchemy ORM models for HL7 message persistence.

The single table ``hl7_messages`` is the audit log for every message that
passes through the routing engine.  It stores:

* The raw HL7 payload (for replay and compliance audit).
* Extracted routing metadata (type, event, facility identifiers).
* The handler's structured output as JSONB (queryable in PostgreSQL).
* Processing status and error details for operational monitoring.

Schema is intentionally denormalised: a single wide row per message gives
fast reads for the common access patterns (look up by ID, filter by type,
recent messages dashboard) without joins.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Use PostgreSQL JSONB when available (supports GIN indexing and operators);
# fall back to generic JSON for SQLite in unit tests.  The type is registered
# on the column so SQLAlchemy selects the right dialect at DDL/DML time.
_JSONB = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Shared declarative base for all SQLAlchemy models."""


class HL7MessageRecord(Base):
    """
    Persistent audit record for a single processed HL7 v2.x message.

    Attributes:
        message_id:             MSH-10 message control ID (natural PK).
        message_type:           Top-level type, e.g. "ADT", "ORM", "ORU".
        message_event:          Trigger event, e.g. "A01", "R01", "O01".
        sending_application:    MSH-3.
        sending_facility:       MSH-4.
        receiving_application:  MSH-5.
        receiving_facility:     MSH-6.
        message_datetime:       Parsed MSH-7 timestamp.
        hl7_version:            MSH-12 version string.
        raw_message:            Full original HL7 payload (verbatim).
        parsed_payload:         Handler output serialised as JSONB.
        handler_name:           Class name of the handler that ran.
        processing_status:      "success" | "error" | "skipped".
        error_message:          Populated when processing_status = "error".
        processed_at:           UTC time handler completed.
        created_at:             UTC insert time (server-side default).
    """

    __tablename__ = "hl7_messages"

    # ── Primary key ───────────────────────────────────────────────────────────
    message_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        comment="MSH-10 message control ID — natural deduplication key",
    )

    # ── Routing metadata ──────────────────────────────────────────────────────
    message_type: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="e.g. ADT, ORM, ORU"
    )
    message_event: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="e.g. A01, R01, O01"
    )
    sending_application: Mapped[str | None] = mapped_column(
        String(128), comment="MSH-3"
    )
    sending_facility: Mapped[str | None] = mapped_column(
        String(128), comment="MSH-4"
    )
    receiving_application: Mapped[str | None] = mapped_column(
        String(128), comment="MSH-5"
    )
    receiving_facility: Mapped[str | None] = mapped_column(
        String(128), comment="MSH-6"
    )
    message_datetime: Mapped[datetime | None] = mapped_column(
        DateTime, comment="Parsed MSH-7 message creation timestamp"
    )
    hl7_version: Mapped[str | None] = mapped_column(
        String(16), comment="MSH-12 HL7 version, e.g. 2.5"
    )

    # ── Payload ───────────────────────────────────────────────────────────────
    raw_message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Original HL7 payload stored verbatim for audit / replay",
    )
    parsed_payload: Mapped[dict | None] = mapped_column(
        _JSONB,
        comment="Handler-specific structured output — queryable via GIN index",
    )

    # ── Processing metadata ───────────────────────────────────────────────────
    handler_name: Mapped[str | None] = mapped_column(
        String(64), comment="Class name of the handler that processed this message"
    )
    processing_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="success",
        comment="success | error | skipped",
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, comment="Human-readable error detail when processing_status = error"
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime, comment="UTC time when handler completed processing"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        comment="UTC row insert time",
    )

    # ── Constraints ───────────────────────────────────────────────────────────
    __table_args__ = (
        CheckConstraint(
            "processing_status IN ('success', 'error', 'skipped')",
            name="ck_hl7_messages_processing_status",
        ),
        Index("ix_hl7_messages_type_event", "message_type", "message_event"),
        Index("ix_hl7_messages_created_at", "created_at"),
        Index(
            "ix_hl7_messages_error_status",
            "processing_status",
            postgresql_where="processing_status != 'success'",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<HL7MessageRecord "
            f"id={self.message_id!r} "
            f"type={self.message_type}^{self.message_event} "
            f"status={self.processing_status!r}>"
        )
