"""
oru_handler.py — Handler for ORU^R01 (Observation Result) messages.

ORU messages carry unsolicited clinical results from diagnostic systems
(lab analyzers, imaging, point-of-care devices) back to ordering systems
or clinical data repositories.  The most common event is ``R01``
(Unsolicited Observation Message).

Each OBX (Observation / Result) segment encodes a single result value:

OBX-2  Value type   NM=Numeric, ST=String, CWE=Coded Element, …
OBX-3  LOINC code   universal identifier for the observation
OBX-5  Result value the actual measurement
OBX-6  Units        e.g. g/dL, K/uL, mg/dL
OBX-7  Reference range  e.g. 4.5-11.0
OBX-8  Abnormal flag    H=High, L=Low, A=Abnormal, AA=Critical, N=Normal
OBX-11 Result status    F=Final, P=Preliminary, C=Corrected, X=Cannot obtain

The handler enriches each result with a human-readable abnormality
classification and a ``critical`` flag for AA (critically abnormal) values,
enabling downstream alerting logic.
"""

from __future__ import annotations

import logging

from ..models.hl7_message import HandlerResult, HL7Message, ObservationResult
from .base_handler import BaseHandler

logger = logging.getLogger(__name__)

# OBX-8 abnormal flags → severity tier for downstream routing
_ABNORMAL_FLAG_SEVERITY: dict[str, str] = {
    "N":  "normal",
    "A":  "abnormal",
    "AA": "critical",
    "H":  "high",
    "HH": "critical_high",
    "L":  "low",
    "LL": "critical_low",
    "U":  "significant_change_up",
    "D":  "significant_change_down",
    "B":  "better",
    "W":  "worse",
    "S":  "susceptible",
    "R":  "resistant",
    "I":  "intermediate",
}

# OBX-11 result status labels
_RESULT_STATUS_LABELS: dict[str, str] = {
    "F": "Final",
    "P": "Preliminary",
    "C": "Corrected",
    "X": "Cannot Obtain",
    "D": "Deleted",
    "I": "Pending",
}


class ORUHandler(BaseHandler):
    """
    Processes ORU^R01 (Observation Result) messages.

    Extracts:

    * Patient demographics (**PID**)
    * Order context from **OBR** (test requested, ordering provider)
    * One structured result dict per **OBX** segment, enriched with
      severity classification and a ``critical`` boolean flag

    The ``critical_results`` list in the payload lets downstream consumers
    immediately identify values that require clinical attention without
    re-parsing the full result set.
    """

    def handle(self, message: HL7Message) -> HandlerResult:
        """
        Process an ORU message.

        Args:
            message: Parsed HL7 ORU message.  ``message.results`` is
                     expected to contain one entry per OBX segment.

        Returns:
            :class:`~hl7_router.models.HandlerResult` with ``payload`` keys:
            ``event``, ``result_count``, ``critical_count``, ``patient``,
            ``order_context``, ``results``, ``critical_results``.
        """
        patient_id = (
            message.patient.patient_id if message.patient else "UNKNOWN"
        )
        logger.info(
            "ORUHandler: processing %s with %d result(s) "
            "for patient_id=%r (msg_id=%r).",
            message.type_event,
            len(message.results),
            patient_id,
            message.message_id,
        )

        enriched_results = [
            self._build_result_dict(r) for r in message.results
        ]
        critical_results = [r for r in enriched_results if r["critical"]]

        if critical_results:
            logger.warning(
                "ORUHandler: %d CRITICAL result(s) in message %r — "
                "downstream alerting required.",
                len(critical_results),
                message.message_id,
            )

        payload = {
            "event": message.message_event,
            "result_count": len(message.results),
            "critical_count": len(critical_results),
            "patient": self._build_patient_dict(message),
            "order_context": self._build_order_context(message),
            "results": enriched_results,
            "critical_results": critical_results,
        }

        return self._make_result(message, payload)

    # ── Private helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _build_patient_dict(message: HL7Message) -> dict:
        p = message.patient
        if not p:
            return {}
        return {
            "patient_id": p.patient_id,
            "full_name": p.full_name,
            "date_of_birth": p.date_of_birth,
            "sex": p.sex,
        }

    @staticmethod
    def _build_order_context(message: HL7Message) -> dict:
        """
        Summarise the first OBR segment for context (test identity, provider).
        """
        if not message.orders:
            return {}
        order = message.orders[0]
        return {
            "placer_order_number": order.placer_order_number,
            "filler_order_number": order.filler_order_number,
            "universal_service_id": order.universal_service_id,
            "ordering_provider": order.ordering_provider,
            "observation_datetime": order.observation_datetime,
        }

    @staticmethod
    def _build_result_dict(result: ObservationResult) -> dict:
        """
        Serialise a single :class:`~hl7_router.models.ObservationResult`
        and enrich it with severity and critical classifications.
        """
        flag = result.abnormal_flags.upper() if result.abnormal_flags else "N"
        severity = _ABNORMAL_FLAG_SEVERITY.get(flag, "unknown")
        critical = flag in ("AA", "HH", "LL")

        status_label = _RESULT_STATUS_LABELS.get(
            result.result_status.upper(), result.result_status
        )

        # Parse LOINC composite: "code^name^system"
        loinc_parts = result.observation_identifier.split("^")
        loinc_code = loinc_parts[0] if loinc_parts else ""
        loinc_name = loinc_parts[1] if len(loinc_parts) > 1 else ""
        loinc_system = loinc_parts[2] if len(loinc_parts) > 2 else ""

        return {
            "set_id": result.set_id,
            "value_type": result.value_type,
            "loinc_code": loinc_code,
            "loinc_name": loinc_name,
            "loinc_system": loinc_system,
            "observation_identifier": result.observation_identifier,
            "observation_value": result.observation_value,
            "units": result.units,
            "reference_range": result.reference_range,
            "abnormal_flag": flag,
            "severity": severity,
            "critical": critical,
            "result_status": result.result_status,
            "result_status_label": status_label,
            "observation_datetime": result.observation_datetime,
        }
