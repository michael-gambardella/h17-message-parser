"""Domain model dataclasses for HL7 v2.x messages."""

from .hl7_message import (
    ADTEvent,
    HandlerResult,
    HL7Message,
    HL7Segment,
    MessageType,
    ObservationResult,
    OrderInfo,
    PatientInfo,
    VisitInfo,
)

__all__ = [
    "ADTEvent",
    "HandlerResult",
    "HL7Message",
    "HL7Segment",
    "MessageType",
    "ObservationResult",
    "OrderInfo",
    "PatientInfo",
    "VisitInfo",
]
