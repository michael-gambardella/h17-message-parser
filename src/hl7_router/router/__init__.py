"""Message routing — dispatches parsed HL7 messages to registered handlers."""

from .message_router import MessageRouter, UnknownMessageTypeError

__all__ = ["MessageRouter", "UnknownMessageTypeError"]
