"""
orm_handler.py — Handler for ORM^O01 (Order Message) messages.

ORM messages initiate or modify orders within a healthcare system — lab
tests, radiology studies, medications, procedures, etc.  The trigger event
is almost always ``O01`` (Order Message), though the order action is encoded
in ORC-1 (Order Control):

ORC-1 Order Control codes (common subset)
------------------------------------------
NW   New Order
CA   Cancel Order
DC   Discontinue Order
XO   Change Order (modify)
RE   Observations / Performed Service to Follow
SC   Status Changed

The handler extracts the full order list (ORC/OBR pairs) and patient
demographics, then packages everything into a structured payload suitable
for downstream laboratory information systems (LIS) or order-entry workflows.
"""

from __future__ import annotations

import logging

from ..models.hl7_message import HandlerResult, HL7Message, OrderInfo
from .base_handler import BaseHandler

logger = logging.getLogger(__name__)

# ORC-1 order control codes → human-readable labels
_ORDER_CONTROL_LABELS: dict[str, str] = {
    "NW": "New Order",
    "CA": "Cancel Order",
    "DC": "Discontinue Order",
    "XO": "Change / Modify Order",
    "RE": "Observations to Follow",
    "SC": "Status Changed",
    "OK": "Order Accepted",
    "UA": "Unable to Accept Order",
    "CR": "Cancelled as Requested",
    "OD": "Order Discontinued",
}


class ORMHandler(BaseHandler):
    """
    Processes ORM^O01 (Order Message) messages.

    Extracts:

    * Patient demographics (**PID**)
    * One or more orders from **ORC** / **OBR** segment pairs
    * Order status and clinical metadata

    The handler normalises each order control code to a human-readable
    label and packages every order into the payload list.
    """

    def handle(self, message: HL7Message) -> HandlerResult:
        """
        Process an ORM message.

        Args:
            message: Parsed HL7 ORM message.  ``message.orders`` is
                     expected to be a non-empty list when ORC/OBR segments
                     are present.

        Returns:
            :class:`~hl7_router.models.HandlerResult` with ``payload`` keys:
            ``event``, ``order_count``, ``patient``, ``orders``.
        """
        patient_id = (
            message.patient.patient_id if message.patient else "UNKNOWN"
        )
        logger.info(
            "ORMHandler: processing %s with %d order(s) "
            "for patient_id=%r (msg_id=%r).",
            message.type_event,
            len(message.orders),
            patient_id,
            message.message_id,
        )

        payload = {
            "event": message.message_event,
            "order_count": len(message.orders),
            "patient": self._build_patient_dict(message),
            "orders": [self._build_order_dict(o) for o in message.orders],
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
    def _build_order_dict(order: OrderInfo) -> dict:
        """Serialise a single :class:`~hl7_router.models.OrderInfo` to a dict."""
        control_label = _ORDER_CONTROL_LABELS.get(
            order.order_control.upper(), order.order_control
        )
        return {
            "order_control": order.order_control,
            "order_control_label": control_label,
            "placer_order_number": order.placer_order_number,
            "filler_order_number": order.filler_order_number,
            "order_status": order.order_status,
            "ordering_provider": order.ordering_provider,
            "universal_service_id": order.universal_service_id,
            "requested_datetime": order.requested_datetime,
            "observation_datetime": order.observation_datetime,
        }
