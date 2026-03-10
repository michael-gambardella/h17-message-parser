"""
hl7_message.py — Typed domain model for HL7 v2.x messages.

All dataclasses here are immutable-friendly plain Python objects with no
framework dependencies, making them trivial to serialise, test, and mock.

HL7 v2.x field indexing convention used throughout:
    Segment fields are 1-based per the HL7 specification.
    e.g. MSH-3 = msh.fields[3], PID-5 = pid.fields[5].
    Index 0 is always the three-character segment ID itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


# ── Enumerations ──────────────────────────────────────────────────────────────


class MessageType(str, Enum):
    """Top-level HL7 message type (MSH-9.1)."""

    ADT = "ADT"    # Admit / Discharge / Transfer
    ORM = "ORM"    # Order (general)
    ORU = "ORU"    # Observation Result (unsolicited)
    ACK = "ACK"    # General acknowledgement
    UNKNOWN = "UNKNOWN"


class ADTEvent(str, Enum):
    """Common ADT trigger events (MSH-9.2)."""

    A01 = "A01"   # Admit / Visit Notification
    A02 = "A02"   # Transfer a Patient
    A03 = "A03"   # Discharge / End Visit
    A04 = "A04"   # Register a Patient
    A05 = "A05"   # Pre-Admit a Patient
    A08 = "A08"   # Update Patient Information
    A11 = "A11"   # Cancel Admit / Visit Notification
    A12 = "A12"   # Cancel Transfer
    A13 = "A13"   # Cancel Discharge / End Visit


# ── Core segment primitive ────────────────────────────────────────────────────


@dataclass
class HL7Segment:
    """
    A single HL7 v2.x segment — e.g. MSH, PID, PV1, OBX.

    Fields are stored as a list of raw strings, 0-indexed internally but
    documented as 1-based per the HL7 specification (fields[0] = segment ID,
    fields[1] = first data field = segment-name-1 in the spec).

    Attributes:
        segment_id: Three-character segment identifier (e.g. "MSH", "PID").
        fields:     List of raw field strings split on the HL7 field separator.
    """

    segment_id: str
    fields: list[str]

    def get_field(self, index: int, default: str = "") -> str:
        """
        Return the field value at the given 1-based index.

        Args:
            index:   1-based field position as defined by the HL7 spec.
            default: Value returned when the field is absent or empty.

        Returns:
            The raw field string, or *default* if out of bounds or blank.
        """
        try:
            value = self.fields[index]
            return value if value else default
        except IndexError:
            return default

    def get_component(
        self, field_index: int, component_index: int, default: str = ""
    ) -> str:
        """
        Return a single component from a composite field.

        Args:
            field_index:     1-based field position.
            component_index: 1-based component position within that field.
            default:         Fallback for absent/empty values.

        Returns:
            The component string, or *default* if absent.
        """
        raw = self.get_field(field_index)
        parts = raw.split("^")
        try:
            value = parts[component_index - 1]
            return value if value else default
        except IndexError:
            return default

    def get_repetition(self, field_index: int, rep_index: int = 0) -> str:
        """
        Return one repetition from a repeating field (separated by '~').

        Args:
            field_index: 1-based field position.
            rep_index:   0-based repetition index.

        Returns:
            The repetition string, or "" if absent.
        """
        raw = self.get_field(field_index)
        parts = raw.split("~")
        try:
            return parts[rep_index]
        except IndexError:
            return ""


# ── Typed sub-objects extracted from specific segments ────────────────────────


@dataclass
class PatientInfo:
    """
    Patient demographics extracted from the PID (Patient Identification) segment.

    Field mapping (per HL7 v2.5 Chapter 3):
        patient_id       ← PID-2  (deprecated but still common)
        patient_id_list  ← PID-3  (preferred; list of identifiers)
        last_name        ← PID-5.1
        first_name       ← PID-5.2
        middle_name      ← PID-5.3
        date_of_birth    ← PID-7  (YYYYMMDD)
        sex              ← PID-8
        address          ← PID-11 (street^^city^state^zip^country)
        phone_home       ← PID-13
        account_number   ← PID-18
        ssn              ← PID-19
    """

    patient_id: str
    patient_id_list: list[str] = field(default_factory=list)
    last_name: str = ""
    first_name: str = ""
    middle_name: str = ""
    date_of_birth: Optional[str] = None
    sex: str = ""
    address: str = ""
    phone_home: str = ""
    account_number: str = ""
    ssn: str = ""

    @property
    def full_name(self) -> str:
        """Human-readable formatted name (Last, First Middle)."""
        parts = [self.last_name]
        given = " ".join(p for p in [self.first_name, self.middle_name] if p)
        if given:
            parts.append(given)
        return ", ".join(parts) if any(parts) else ""


@dataclass
class VisitInfo:
    """
    Patient visit data extracted from the PV1 (Patient Visit) segment.

    Field mapping (per HL7 v2.5 Chapter 3):
        patient_class       ← PV1-2  (I=Inpatient, O=Outpatient, E=Emergency)
        assigned_location   ← PV1-3  (point-of-care^room^bed^facility)
        admission_type      ← PV1-4
        attending_doctor    ← PV1-7  (ID^Last^First^...)
        visit_number        ← PV1-19
        admit_datetime      ← PV1-44 (YYYYMMDDHHMMSS)
        discharge_datetime  ← PV1-45 (YYYYMMDDHHMMSS)
    """

    patient_class: str = ""
    assigned_location: str = ""
    admission_type: str = ""
    attending_doctor: str = ""
    visit_number: str = ""
    admit_datetime: Optional[str] = None
    discharge_datetime: Optional[str] = None


@dataclass
class OrderInfo:
    """
    Order data extracted from ORC (Common Order) and OBR (Observation Request)
    segment pairs found in ORM messages.

    Field mapping:
        order_control           ← ORC-1  (NW=New, CA=Cancel, etc.)
        placer_order_number     ← ORC-2 / OBR-2
        filler_order_number     ← ORC-3 / OBR-3
        order_status            ← ORC-5
        ordering_provider       ← ORC-12 (ID^Last^First)
        universal_service_id    ← OBR-4  (code^text^codingSystem)
        requested_datetime      ← OBR-6  (YYYYMMDDHHMMSS)
        observation_datetime    ← OBR-7  (YYYYMMDDHHMMSS)
    """

    order_control: str = ""
    placer_order_number: str = ""
    filler_order_number: str = ""
    order_status: str = ""
    ordering_provider: str = ""
    universal_service_id: str = ""
    requested_datetime: Optional[str] = None
    observation_datetime: Optional[str] = None


@dataclass
class ObservationResult:
    """
    A single lab or clinical result from an OBX (Observation/Result) segment.

    Field mapping (per HL7 v2.5 Chapter 7):
        set_id                  ← OBX-1  (sequence number)
        value_type              ← OBX-2  (NM=Numeric, ST=String, etc.)
        observation_identifier  ← OBX-3  (LOINC code^name^system)
        observation_value       ← OBX-5
        units                   ← OBX-6
        reference_range         ← OBX-7
        abnormal_flags          ← OBX-8  (H=High, L=Low, A=Abnormal, N=Normal)
        result_status           ← OBX-11 (F=Final, P=Preliminary, C=Corrected)
        observation_datetime    ← OBX-14
    """

    set_id: str = ""
    value_type: str = ""
    observation_identifier: str = ""
    observation_value: str = ""
    units: str = ""
    reference_range: str = ""
    abnormal_flags: str = ""
    result_status: str = ""
    observation_datetime: Optional[str] = None

    @property
    def is_abnormal(self) -> bool:
        """True when the result carries an abnormal flag (H, L, A, AA, etc.)."""
        return bool(self.abnormal_flags and self.abnormal_flags.upper() != "N")


# ── Top-level message container ───────────────────────────────────────────────


@dataclass
class HL7Message:
    """
    A fully parsed HL7 v2.x message with typed fields and a segment index.

    Produced by :class:`~hl7_router.parser.HL7Parser` after the raw string
    has been tokenised and all common segments have been extracted into typed
    sub-objects.

    Attributes:
        message_id:             Unique message control ID (MSH-10).
        message_type:           Top-level type enum (ADT, ORM, ORU, …).
        message_event:          Trigger event string (A01, R01, O01, …).
        sending_application:    MSH-3 sending application name.
        sending_facility:       MSH-4 sending facility identifier.
        receiving_application:  MSH-5 receiving application name.
        receiving_facility:     MSH-6 receiving facility identifier.
        timestamp:              Parsed MSH-7 message creation datetime.
        version:                HL7 version string from MSH-12 (e.g. "2.5").
        segments:               Dict mapping segment ID → list of HL7Segment.
        raw:                    Original raw HL7 message string (audit copy).
        patient:                Extracted PatientInfo (if PID present).
        visit:                  Extracted VisitInfo (if PV1 present).
        orders:                 List of OrderInfo (from ORC/OBR pairs).
        results:                List of ObservationResult (from OBX segments).
    """

    message_id: str
    message_type: MessageType
    message_event: str
    sending_application: str
    sending_facility: str
    receiving_application: str
    receiving_facility: str
    timestamp: Optional[datetime]
    version: str
    segments: dict[str, list[HL7Segment]]
    raw: str
    patient: Optional[PatientInfo] = None
    visit: Optional[VisitInfo] = None
    orders: list[OrderInfo] = field(default_factory=list)
    results: list[ObservationResult] = field(default_factory=list)

    # ── Convenience accessors ─────────────────────────────────────────────────

    def get_segment(self, segment_id: str) -> Optional[HL7Segment]:
        """Return the first segment of the given type, or None if absent."""
        segs = self.segments.get(segment_id, [])
        return segs[0] if segs else None

    def get_all_segments(self, segment_id: str) -> list[HL7Segment]:
        """Return all segments of the given type (e.g. multiple OBX)."""
        return self.segments.get(segment_id, [])

    @property
    def type_event(self) -> str:
        """Composite type string, e.g. 'ADT^A01'."""
        if self.message_event:
            return f"{self.message_type.value}^{self.message_event}"
        return self.message_type.value


# ── Handler output ────────────────────────────────────────────────────────────


@dataclass
class HandlerResult:
    """
    The structured result produced by a message handler after processing.

    Handlers return this object; the router passes it to the storage layer.

    Attributes:
        message_id:     MSH-10 message control ID (matches source message).
        message_type:   String value of MessageType (e.g. "ADT").
        message_event:  Trigger event (e.g. "A01").
        status:         Processing outcome: "success" | "error" | "skipped".
        handler_name:   Class name of the handler that produced this result.
        processed_at:   UTC datetime when processing completed.
        payload:        Handler-specific structured output (serialisable dict).
        error_message:  Human-readable error detail when status == "error".
    """

    message_id: str
    message_type: str
    message_event: str
    status: str   # "success" | "error" | "skipped"
    handler_name: str
    processed_at: datetime
    payload: dict
    error_message: Optional[str] = None
