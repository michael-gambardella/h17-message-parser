"""
test_router.py — Unit tests for MessageRouter.

Tests cover:
- Handler registration and lookup
- Successful routing to the correct handler
- Default (fallback) handler behaviour
- UnknownMessageTypeError when no handler and no default registered
- Handler replacement warning (registering twice for same type)
- Router introspection (registered_types, __repr__)
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, call, patch

import pytest

from hl7_router.handlers.base_handler import BaseHandler
from hl7_router.models.hl7_message import HandlerResult, HL7Message, MessageType
from hl7_router.router.message_router import MessageRouter, UnknownMessageTypeError


# ── Helper: build a minimal mock HandlerResult ────────────────────────────────


def _make_mock_result(message_id: str = "MSGTEST") -> HandlerResult:
    return HandlerResult(
        message_id=message_id,
        message_type="ADT",
        message_event="A01",
        status="success",
        handler_name="MockHandler",
        processed_at=datetime.now(tz=timezone.utc),
        payload={},
    )


# ── Helper: build a minimal mock HL7Message ───────────────────────────────────


def _make_mock_message(
    message_type: MessageType = MessageType.ADT,
    message_event: str = "A01",
    message_id: str = "MSGTEST",
) -> MagicMock:
    msg = MagicMock(spec=HL7Message)
    msg.message_type = message_type
    msg.message_event = message_event
    msg.message_id = message_id
    msg.type_event = f"{message_type.value}^{message_event}"
    return msg


# ── Helper: build a mock handler ─────────────────────────────────────────────


def _make_mock_handler(result: HandlerResult | None = None) -> MagicMock:
    handler = MagicMock(spec=BaseHandler)
    handler.handle.return_value = result or _make_mock_result()
    return handler


# ─────────────────────────────────────────────────────────────────────────────
# Registration tests
# ─────────────────────────────────────────────────────────────────────────────


class TestHandlerRegistration:
    def test_register_single_handler(self):
        router = MessageRouter()
        handler = _make_mock_handler()
        router.register(MessageType.ADT, handler)
        assert "ADT" in router.registered_types

    def test_register_multiple_handlers(self):
        router = MessageRouter()
        router.register(MessageType.ADT, _make_mock_handler())
        router.register(MessageType.ORM, _make_mock_handler())
        router.register(MessageType.ORU, _make_mock_handler())
        assert set(router.registered_types) == {"ADT", "ORM", "ORU"}

    def test_registered_types_empty_by_default(self):
        router = MessageRouter()
        assert router.registered_types == []

    def test_replacing_handler_emits_warning(self, caplog):
        router = MessageRouter()
        router.register(MessageType.ADT, _make_mock_handler())
        import logging
        with caplog.at_level(logging.WARNING):
            router.register(MessageType.ADT, _make_mock_handler())
        assert "Replacing" in caplog.text

    def test_set_default_handler(self):
        router = MessageRouter()
        default = _make_mock_handler()
        router.set_default_handler(default)
        assert router._default_handler is default


# ─────────────────────────────────────────────────────────────────────────────
# Routing tests
# ─────────────────────────────────────────────────────────────────────────────


class TestRouting:
    def test_routes_adt_to_adt_handler(self):
        router = MessageRouter()
        adt_handler = _make_mock_handler()
        router.register(MessageType.ADT, adt_handler)

        msg = _make_mock_message(MessageType.ADT)
        result = router.route(msg)

        adt_handler.handle.assert_called_once_with(msg)

    def test_routes_orm_to_orm_handler(self):
        router = MessageRouter()
        orm_handler = _make_mock_handler()
        router.register(MessageType.ORM, orm_handler)

        msg = _make_mock_message(MessageType.ORM, "O01")
        router.route(msg)

        orm_handler.handle.assert_called_once_with(msg)

    def test_routes_oru_to_oru_handler(self):
        router = MessageRouter()
        oru_handler = _make_mock_handler()
        router.register(MessageType.ORU, oru_handler)

        msg = _make_mock_message(MessageType.ORU, "R01")
        router.route(msg)

        oru_handler.handle.assert_called_once_with(msg)

    def test_result_returned_from_handler(self):
        router = MessageRouter()
        expected_result = _make_mock_result("MSG42")
        handler = _make_mock_handler(expected_result)
        router.register(MessageType.ADT, handler)

        result = router.route(_make_mock_message(MessageType.ADT))
        assert result is expected_result

    def test_unknown_type_without_default_raises(self):
        router = MessageRouter()
        msg = _make_mock_message(MessageType.UNKNOWN)
        with pytest.raises(UnknownMessageTypeError, match="UNKNOWN"):
            router.route(msg)

    def test_unknown_type_with_default_uses_default(self):
        router = MessageRouter()
        default_handler = _make_mock_handler()
        router.set_default_handler(default_handler)

        msg = _make_mock_message(MessageType.UNKNOWN)
        router.route(msg)

        default_handler.handle.assert_called_once_with(msg)

    def test_error_message_includes_type_and_id(self):
        router = MessageRouter()
        msg = _make_mock_message(MessageType.ACK, "Z99", "MSG_ORPHAN")
        with pytest.raises(UnknownMessageTypeError) as exc_info:
            router.route(msg)
        err = str(exc_info.value)
        assert "ACK" in err
        assert "MSG_ORPHAN" in err


# ─────────────────────────────────────────────────────────────────────────────
# Integration: router + real parsed messages
# ─────────────────────────────────────────────────────────────────────────────


class TestRouterIntegration:
    """Wire the real router with real parsed messages (no mocks)."""

    def test_routes_real_adt_message(
        self, router: MessageRouter, parsed_adt_a01: HL7Message
    ):
        result = router.route(parsed_adt_a01)
        assert result.status == "success"
        assert result.message_type == "ADT"
        assert result.message_event == "A01"

    def test_routes_real_orm_message(
        self, router: MessageRouter, parsed_orm_o01: HL7Message
    ):
        result = router.route(parsed_orm_o01)
        assert result.status == "success"
        assert result.message_type == "ORM"

    def test_routes_real_oru_message(
        self, router: MessageRouter, parsed_oru_r01: HL7Message
    ):
        result = router.route(parsed_oru_r01)
        assert result.status == "success"
        assert result.message_type == "ORU"

    def test_router_repr(self, router: MessageRouter):
        repr_str = repr(router)
        assert "MessageRouter" in repr_str
