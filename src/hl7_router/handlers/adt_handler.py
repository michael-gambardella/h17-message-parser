"""
adt_handler.py — Handler for ADT (Admit / Discharge / Transfer) messages.

ADT messages are the most common HL7 message type in hospital systems.
They fire on every patient movement: admission, discharge, transfer, bed
assignment change, demographic update, and more.

Supported trigger events
------------------------
A01  Admit / Visit Notification
A02  Transfer a Patient
A03  Discharge / End Visit
A04  Register a Patient
A05  Pre-Admit a Patient
A08  Update Patient Information
A11  Cancel Admit / Visit Notification
A12  Cancel Transfer
A13  Cancel Discharge / End Visit

For unrecognised events the handler still succeeds — it extracts whatever
data it can and marks the event type as-is.
"""

from __future__ import annotations

import logging

from ..models.hl7_message import HandlerResult, HL7Message
from .base_handler import BaseHandler

logger = logging.getLogger(__name__)

# Human-readable description for each ADT trigger event
_ADT_EVENT_LABELS: dict[str, str] = {
    "A01": "Admit / Visit Notification",
    "A02": "Transfer a Patient",
    "A03": "Discharge / End Visit",
    "A04": "Register a Patient",
    "A05": "Pre-Admit a Patient",
    "A08": "Update Patient Information",
    "A11": "Cancel Admit / Visit Notification",
    "A12": "Cancel Transfer",
    "A13": "Cancel Discharge / End Visit",
}


class ADTHandler(BaseHandler):
    """
    Processes ADT messages and extracts patient, visit, and event metadata.

    The handler pulls information from:

    * **EVN** — event type and operator identity
    * **PID** — patient demographics (already extracted into
      :attr:`~hl7_router.models.HL7Message.patient`)
    * **PV1** — patient visit / location data (already in
      :attr:`~hl7_router.models.HL7Message.visit`)

    The resulting ``payload`` dict is structured for downstream persistence
    and notification workflows.
    """

    def handle(self, message: HL7Message) -> HandlerResult:
        """
        Process an ADT message.

        Args:
            message: Parsed HL7 ADT message.  ``message.patient`` and
                     ``message.visit`` are expected to be populated.

        Returns:
            :class:`~hl7_router.models.HandlerResult` with ``payload`` keys:
            ``event_type``, ``event_description``, ``patient``, ``visit``,
            ``event_metadata``.
        """
        event = message.message_event.upper()
        description = _ADT_EVENT_LABELS.get(event, f"Unknown ADT event: {event}")

        patient_id = (
            message.patient.patient_id if message.patient else "UNKNOWN"
        )
        logger.info(
            "ADTHandler: processing %s (%s) for patient_id=%r (msg_id=%r).",
            event,
            description,
            patient_id,
            message.message_id,
        )

        payload = {
            "event_type": event,
            "event_description": description,
            "patient": self._build_patient_dict(message),
            "visit": self._build_visit_dict(message),
            "event_metadata": self._build_event_metadata(message),
        }

        return self._make_result(message, payload)

    # ── Private helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _build_patient_dict(message: HL7Message) -> dict:
        """Serialise :attr:`~hl7_router.models.HL7Message.patient` to a dict."""
        p = message.patient
        if not p:
            return {}
        return {
            "patient_id": p.patient_id,
            "patient_id_list": p.patient_id_list,
            "full_name": p.full_name,
            "name": {
                "last": p.last_name,
                "first": p.first_name,
                "middle": p.middle_name,
            },
            "date_of_birth": p.date_of_birth,
            "sex": p.sex,
            "address": p.address,
            "phone_home": p.phone_home,
            "account_number": p.account_number,
        }

    @staticmethod
    def _build_visit_dict(message: HL7Message) -> dict:
        """Serialise :attr:`~hl7_router.models.HL7Message.visit` to a dict."""
        v = message.visit
        if not v:
            return {}
        return {
            "patient_class": v.patient_class,
            "assigned_location": v.assigned_location,
            "admission_type": v.admission_type,
            "attending_doctor": v.attending_doctor,
            "visit_number": v.visit_number,
            "admit_datetime": v.admit_datetime,
            "discharge_datetime": v.discharge_datetime,
        }

    @staticmethod
    def _build_event_metadata(message: HL7Message) -> dict:
        """Extract EVN segment fields as a plain dict."""
        evn = message.get_segment("EVN")
        if not evn:
            return {}
        return {
            "event_type_code": evn.get_field(1),
            "recorded_datetime": evn.get_field(2),
            "event_reason_code": evn.get_field(4),
            "operator_id": evn.get_field(5),
            "event_occurred": evn.get_field(6),
        }
