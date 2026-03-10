"""
message_router.py — HL7 message type dispatcher.

The router is the central hub of the processing pipeline.  It maintains a
registry of handlers keyed by :class:`~hl7_router.models.MessageType` and
dispatches each parsed :class:`~hl7_router.models.HL7Message` to the
appropriate handler.

Typical usage::

    from hl7_router.router import MessageRouter
    from hl7_router.handlers import ADTHandler, ORMHandler, ORUHandler
    from hl7_router.models import MessageType
    from hl7_router.storage import HL7MessageRepository

    repo = HL7MessageRepository(database_url)
    router = MessageRouter()
    router.register(MessageType.ADT, ADTHandler(repo))
    router.register(MessageType.ORM, ORMHandler(repo))
    router.register(MessageType.ORU, ORUHandler(repo))

    result = router.route(parsed_message)
"""

from __future__ import annotations

import logging
from typing import Optional

from ..handlers.base_handler import BaseHandler
from ..models.hl7_message import HandlerResult, HL7Message, MessageType

logger = logging.getLogger(__name__)


class UnknownMessageTypeError(Exception):
    """
    Raised by :class:`MessageRouter` when no handler is registered for the
    incoming message type and no default handler has been configured.
    """


class MessageRouter:
    """
    Routes parsed HL7 messages to the correct handler by message type.

    The router is intentionally decoupled from concrete handler
    implementations — it only depends on the :class:`BaseHandler` interface.
    This makes it trivial to add new message types, swap implementations,
    or inject mock handlers during testing.

    Handler registry
    ~~~~~~~~~~~~~~~~
    Handlers are registered with :meth:`register` keyed by
    :class:`~hl7_router.models.MessageType`.  The optional default handler
    (set via :meth:`set_default_handler`) catches all unregistered types.

    Observability
    ~~~~~~~~~~~~~
    Every routing decision is logged at INFO level, including the chosen
    handler class name, message type, event, and control ID.
    """

    def __init__(self) -> None:
        self._handlers: dict[MessageType, BaseHandler] = {}
        self._default_handler: Optional[BaseHandler] = None

    # ── Registration ───────────────────────────────────────────────────────────

    def register(self, message_type: MessageType, handler: BaseHandler) -> None:
        """
        Register a handler for the given message type.

        Registering a second handler for the same type silently replaces the
        first; a WARNING is emitted so the caller can detect misconfiguration.

        Args:
            message_type: The :class:`~hl7_router.models.MessageType` enum
                          value this handler should receive.
            handler:      A concrete :class:`BaseHandler` implementation.
        """
        if message_type in self._handlers:
            logger.warning(
                "Replacing existing handler '%s' for message type '%s' "
                "with '%s'.",
                self._handlers[message_type].__class__.__name__,
                message_type.value,
                handler.__class__.__name__,
            )

        self._handlers[message_type] = handler
        logger.info(
            "Registered handler '%s' for message type '%s'.",
            handler.__class__.__name__,
            message_type.value,
        )

    def set_default_handler(self, handler: BaseHandler) -> None:
        """
        Configure a catch-all handler for unregistered message types.

        Args:
            handler: The fallback :class:`BaseHandler` implementation.
        """
        self._default_handler = handler
        logger.info(
            "Default handler set to '%s'.", handler.__class__.__name__
        )

    # ── Routing ────────────────────────────────────────────────────────────────

    def route(self, message: HL7Message) -> HandlerResult:
        """
        Dispatch a parsed HL7 message to its registered handler.

        Resolution order:
        1. Exact match on ``message.message_type``.
        2. Default handler (if configured).
        3. Raise :class:`UnknownMessageTypeError`.

        Args:
            message: The fully parsed :class:`~hl7_router.models.HL7Message`.

        Returns:
            The :class:`~hl7_router.models.HandlerResult` produced by the
            selected handler.

        Raises:
            UnknownMessageTypeError: When no handler is found and no default
                                     handler is configured.
        """
        handler = self._handlers.get(message.message_type)

        if handler is None:
            if self._default_handler is not None:
                logger.warning(
                    "No handler registered for '%s'; routing to default handler.",
                    message.message_type.value,
                )
                handler = self._default_handler
            else:
                raise UnknownMessageTypeError(
                    f"No handler registered for message type "
                    f"'{message.message_type.value}' "
                    f"(event={message.message_event!r}, "
                    f"id={message.message_id!r}). "
                    "Register a handler with MessageRouter.register() or "
                    "configure a default with MessageRouter.set_default_handler()."
                )

        logger.info(
            "Routing %s (id=%r) to %s.",
            message.type_event,
            message.message_id,
            handler.__class__.__name__,
        )
        return handler.handle(message)

    # ── Introspection ──────────────────────────────────────────────────────────

    @property
    def registered_types(self) -> list[str]:
        """Return the list of message type strings currently registered."""
        return [mt.value for mt in self._handlers]

    def __repr__(self) -> str:
        types = ", ".join(self.registered_types) or "none"
        return f"<MessageRouter handlers=[{types}]>"
