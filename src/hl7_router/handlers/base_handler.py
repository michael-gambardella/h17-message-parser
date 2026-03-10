"""
base_handler.py — Abstract base class for all HL7 message handlers.

Every concrete handler (ADT, ORM, ORU, …) inherits from :class:`BaseHandler`
and must implement the single :meth:`handle` method.  The base class provides
the :meth:`_make_result` factory, which enforces a consistent
:class:`~hl7_router.models.HandlerResult` structure across all handlers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from ..models.hl7_message import HandlerResult, HL7Message


class BaseHandler(ABC):
    """
    Abstract base for HL7 message type handlers.

    Subclass contract
    ~~~~~~~~~~~~~~~~~
    Subclasses must implement :meth:`handle`.  They should call
    :meth:`_make_result` to construct the return value, ensuring
    that all handlers produce a uniformly structured
    :class:`~hl7_router.models.HandlerResult`.

    Error handling
    ~~~~~~~~~~~~~~
    If an unexpected exception occurs inside :meth:`handle`, subclasses
    should catch it and return a result with ``status="error"`` and an
    informative ``error_message`` rather than letting the exception
    propagate — unless the error is truly unrecoverable.
    """

    @abstractmethod
    def handle(self, message: HL7Message) -> HandlerResult:
        """
        Process a parsed HL7 message and return a structured result.

        Args:
            message: The fully parsed and enriched
                     :class:`~hl7_router.models.HL7Message`.

        Returns:
            A :class:`~hl7_router.models.HandlerResult` capturing the
            processing outcome and extracted payload.
        """
        ...

    # ── Factory helper ─────────────────────────────────────────────────────────

    def _make_result(
        self,
        message: HL7Message,
        payload: dict,
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> HandlerResult:
        """
        Construct a :class:`~hl7_router.models.HandlerResult` for *message*.

        Args:
            message:       The HL7 message that was processed.
            payload:       Handler-specific structured output.  Must be JSON-
                           serialisable (the storage layer will persist it as
                           a JSONB column).
            status:        Processing outcome: ``"success"``, ``"error"``, or
                           ``"skipped"``.  Defaults to ``"success"``.
            error_message: Human-readable description of any error; set this
                           when ``status="error"``.

        Returns:
            A fully populated :class:`~hl7_router.models.HandlerResult`.
        """
        return HandlerResult(
            message_id=message.message_id,
            message_type=message.message_type.value,
            message_event=message.message_event,
            status=status,
            handler_name=self.__class__.__name__,
            processed_at=datetime.now(tz=timezone.utc),
            payload=payload,
            error_message=error_message,
        )
