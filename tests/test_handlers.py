"""
test_handlers.py — Unit tests for ADTHandler, ORMHandler, and ORUHandler.

Tests verify that each handler:
1. Returns a HandlerResult with status="success".
2. Correctly populates the payload with expected keys and values.
3. Handles missing optional segments gracefully (no KeyError / AttributeError).
4. Emits appropriate log warnings for critical results (ORU).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest

from hl7_router.handlers.adt_handler import ADTHandler, _ADT_EVENT_LABELS
from hl7_router.handlers.orm_handler import ORMHandler, _ORDER_CONTROL_LABELS
from hl7_router.handlers.oru_handler import ORUHandler, _ABNORMAL_FLAG_SEVERITY
from hl7_router.models.hl7_message import (
    HL7Message,
    HL7Segment,
    MessageType,
    ObservationResult,
    OrderInfo,
    PatientInfo,
    VisitInfo,
)
from hl7_router.parser.hl7_parser import HL7Parser


# ─────────────────────────────────────────────────────────────────────────────
# ADTHandler
# ─────────────────────────────────────────────────────────────────────────────


class TestADTHandler:
    def test_status_is_success(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.status == "success"

    def test_handler_name(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.handler_name == "ADTHandler"

    def test_message_id_matches(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.message_id == "MSG000001"

    def test_payload_has_required_keys(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert {"event_type", "event_description", "patient", "visit", "event_metadata"} <= result.payload.keys()

    def test_event_type_is_a01(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.payload["event_type"] == "A01"

    def test_event_description_matches_label(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.payload["event_description"] == _ADT_EVENT_LABELS["A01"]

    def test_patient_payload_has_name(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        name = result.payload["patient"]["name"]
        assert name["last"] == "DOE"
        assert name["first"] == "JOHN"

    def test_patient_payload_full_name(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.payload["patient"]["full_name"] == "DOE, JOHN WILLIAM"

    def test_visit_payload_has_patient_class(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        assert result.payload["visit"]["patient_class"] == "I"

    def test_event_metadata_has_event_type_code(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a01)
        # EVN-1 in the fixture is "A01"
        assert result.payload["event_metadata"]["event_type_code"] == "A01"

    def test_processed_at_is_recent(
        self, adt_handler: ADTHandler, parsed_adt_a01: HL7Message
    ):
        before = datetime.now(tz=timezone.utc)
        result = adt_handler.handle(parsed_adt_a01)
        after = datetime.now(tz=timezone.utc)
        assert before <= result.processed_at <= after

    def test_a03_discharge_event(
        self, adt_handler: ADTHandler, parsed_adt_a03: HL7Message
    ):
        result = adt_handler.handle(parsed_adt_a03)
        assert result.payload["event_type"] == "A03"
        assert "Discharge" in result.payload["event_description"]

    def test_unknown_event_code_in_description(
        self, parser: HL7Parser, adt_handler: ADTHandler
    ):
        raw = (
            "MSH|^~\\&|APP|FAC|APP2|FAC2|20230101||ADT^A99|MSG001|P|2.5\r"
            "PID|1||MRN001||SMITH^JANE\r"
        )
        msg = parser.parse(raw)
        result = adt_handler.handle(msg)
        assert "A99" in result.payload["event_description"]

    def test_handles_message_without_evn(
        self, parser: HL7Parser, adt_handler: ADTHandler
    ):
        """Handler must not crash when EVN segment is absent."""
        raw = (
            "MSH|^~\\&|APP|FAC|APP2|FAC2|20230101||ADT^A01|MSG002|P|2.5\r"
            "PID|1||MRN002||JONES^BOB\r"
        )
        msg = parser.parse(raw)
        result = adt_handler.handle(msg)
        assert result.status == "success"
        assert result.payload["event_metadata"] == {}

    def test_handles_message_without_pv1(
        self, parser: HL7Parser, adt_handler: ADTHandler
    ):
        """Handler must not crash when PV1 segment is absent."""
        raw = (
            "MSH|^~\\&|APP|FAC|APP2|FAC2|20230101||ADT^A01|MSG003|P|2.5\r"
            "EVN|A01|20230101\r"
            "PID|1||MRN003||BROWN^ALICE\r"
        )
        msg = parser.parse(raw)
        result = adt_handler.handle(msg)
        assert result.payload["visit"] == {}


# ─────────────────────────────────────────────────────────────────────────────
# ORMHandler
# ─────────────────────────────────────────────────────────────────────────────


class TestORMHandler:
    def test_status_is_success(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert result.status == "success"

    def test_handler_name(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert result.handler_name == "ORMHandler"

    def test_order_count_in_payload(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert result.payload["order_count"] == 1

    def test_orders_list_length(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert len(result.payload["orders"]) == 1

    def test_new_order_control_label(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        order = result.payload["orders"][0]
        assert order["order_control"] == "NW"
        assert order["order_control_label"] == _ORDER_CONTROL_LABELS["NW"]

    def test_placer_order_number(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert result.payload["orders"][0]["placer_order_number"] == "PLAC001"

    def test_universal_service_id_has_loinc(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert "1556-0" in result.payload["orders"][0]["universal_service_id"]

    def test_patient_in_payload(
        self, orm_handler: ORMHandler, parsed_orm_o01: HL7Message
    ):
        result = orm_handler.handle(parsed_orm_o01)
        assert result.payload["patient"]["patient_id"] == "MRN123456"


# ─────────────────────────────────────────────────────────────────────────────
# ORUHandler
# ─────────────────────────────────────────────────────────────────────────────


class TestORUHandler:
    def test_status_is_success(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        assert result.status == "success"

    def test_result_count_in_payload(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        assert result.payload["result_count"] == 8

    def test_results_list_length(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        assert len(result.payload["results"]) == 8

    def test_critical_count_zero_for_normal_results(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        assert result.payload["critical_count"] == 0

    def test_wbc_result_fields(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        wbc = result.payload["results"][0]
        assert wbc["loinc_code"] == "6690-2"
        assert wbc["observation_value"] == "7.5"
        assert wbc["units"] == "K/uL"
        assert wbc["severity"] == "normal"
        assert wbc["critical"] is False

    def test_result_status_label_final(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        for r in result.payload["results"]:
            assert r["result_status_label"] == "Final"

    def test_critical_result_detected(
        self, oru_handler: ORUHandler, parser: HL7Parser
    ):
        """Inject a critically high WBC (HH flag) and verify detection."""
        raw = (
            "MSH|^~\\&|LAB|FAC|APP|FAC2|20230615||ORU^R01|MSG005|P|2.5\r"
            "PID|1||MRN999||CRITICAL^PATIENT\r"
            "OBR|1|PLAC002|FILL002|1556-0^CBC^LN|||20230615\r"
            "OBX|1|NM|6690-2^WBC^LN||88.0|K/uL|4.5-11.0|HH||HH|F||20230615\r"
        )
        msg = parser.parse(raw)
        result = oru_handler.handle(msg)
        assert result.payload["critical_count"] == 1
        assert len(result.payload["critical_results"]) == 1
        assert result.payload["critical_results"][0]["critical"] is True
        assert result.payload["critical_results"][0]["severity"] == "critical_high"

    def test_order_context_populated(
        self, oru_handler: ORUHandler, parsed_oru_r01: HL7Message
    ):
        result = oru_handler.handle(parsed_oru_r01)
        ctx = result.payload["order_context"]
        assert ctx["placer_order_number"] == "PLAC001"

    def test_critical_log_emitted(
        self, oru_handler: ORUHandler, parser: HL7Parser, caplog
    ):
        """Verify that a WARNING is logged when critical results are found."""
        raw = (
            "MSH|^~\\&|LAB|FAC|APP|FAC2|20230615||ORU^R01|MSG006|P|2.5\r"
            "PID|1||MRN777||CRIT^PATIENT\r"
            "OBR|1|PL003|FL003|1556-0^CBC^LN\r"
            "OBX|1|NM|6690-2^WBC^LN||90.0|K/uL|4.5-11.0|HH||HH|F\r"
        )
        msg = parser.parse(raw)
        with caplog.at_level(logging.WARNING):
            oru_handler.handle(msg)
        assert "CRITICAL" in caplog.text
