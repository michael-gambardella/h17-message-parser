"""
test_parser.py — Unit tests for the HL7 v2.x message parser.

Tests cover:
- MSH header field extraction (message ID, type, event, version, facilities)
- Patient demographics (PID) extraction
- Visit information (PV1) extraction
- Order (ORC/OBR) extraction
- Observation result (OBX) extraction
- HL7 datetime parsing (full, partial, invalid)
- Error handling (empty input, missing MSH, malformed messages)
- HL7Segment field/component accessors
"""

from __future__ import annotations

from datetime import datetime

import pytest

from hl7_router.models.hl7_message import HL7Message, HL7Segment, MessageType
from hl7_router.parser.hl7_parser import HL7ParseError, HL7Parser


# ─────────────────────────────────────────────────────────────────────────────
# HL7Segment accessor unit tests
# ─────────────────────────────────────────────────────────────────────────────


class TestHL7Segment:
    def test_get_field_returns_value(self):
        seg = HL7Segment("PID", ["PID", "", "MRN123", "DOE^JOHN"])
        assert seg.get_field(2) == "MRN123"

    def test_get_field_out_of_bounds_returns_default(self):
        seg = HL7Segment("PID", ["PID"])
        assert seg.get_field(99) == ""
        assert seg.get_field(99, default="NONE") == "NONE"

    def test_get_field_empty_string_returns_default(self):
        seg = HL7Segment("PID", ["PID", ""])
        assert seg.get_field(1) == ""  # empty but present — no default applied

    def test_get_component_splits_on_caret(self):
        seg = HL7Segment("PID", ["PID", "", "", "", "", "DOE^JOHN^WILLIAM"])
        assert seg.get_component(5, 1) == "DOE"
        assert seg.get_component(5, 2) == "JOHN"
        assert seg.get_component(5, 3) == "WILLIAM"

    def test_get_component_out_of_bounds_returns_default(self):
        seg = HL7Segment("PID", ["PID", "", "", "", "", "DOE^JOHN"])
        assert seg.get_component(5, 10) == ""

    def test_get_repetition_splits_on_tilde(self):
        seg = HL7Segment("PID", ["PID", "", "", "MRN1~MRN2~MRN3"])
        assert seg.get_repetition(3, 0) == "MRN1"
        assert seg.get_repetition(3, 1) == "MRN2"
        assert seg.get_repetition(3, 2) == "MRN3"

    def test_get_repetition_out_of_bounds_returns_empty(self):
        seg = HL7Segment("PID", ["PID", "", "", "MRN1"])
        assert seg.get_repetition(3, 99) == ""


# ─────────────────────────────────────────────────────────────────────────────
# Parser error handling
# ─────────────────────────────────────────────────────────────────────────────


class TestParserErrorHandling:
    def test_raises_on_empty_string(self, parser: HL7Parser):
        with pytest.raises(HL7ParseError, match="empty"):
            parser.parse("")

    def test_raises_on_whitespace_only(self, parser: HL7Parser):
        with pytest.raises(HL7ParseError, match="empty"):
            parser.parse("   \n  ")

    def test_raises_on_missing_msh(self, parser: HL7Parser):
        with pytest.raises(HL7ParseError, match="MSH"):
            parser.parse("PID|1||MRN123\rPV1|1|I")

    def test_raises_on_none_input(self, parser: HL7Parser):
        with pytest.raises((HL7ParseError, AttributeError)):
            parser.parse(None)  # type: ignore[arg-type]


# ─────────────────────────────────────────────────────────────────────────────
# ADT^A01 — Admit message
# ─────────────────────────────────────────────────────────────────────────────


class TestADTA01Parsing:
    def test_message_type_is_adt(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.message_type == MessageType.ADT

    def test_message_event_is_a01(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.message_event == "A01"

    def test_message_id(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.message_id == "MSG000001"

    def test_sending_application(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.sending_application == "SENDING_APP"

    def test_sending_facility(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.sending_facility == "BOSTON_GENERAL"

    def test_hl7_version(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.version == "2.5"

    def test_type_event_property(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.type_event == "ADT^A01"

    def test_timestamp_parsed(self, parsed_adt_a01: HL7Message):
        assert isinstance(parsed_adt_a01.timestamp, datetime)
        assert parsed_adt_a01.timestamp.year == 2023
        assert parsed_adt_a01.timestamp.month == 6
        assert parsed_adt_a01.timestamp.day == 15

    def test_patient_extracted(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient is not None

    def test_patient_last_name(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient.last_name == "DOE"

    def test_patient_first_name(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient.first_name == "JOHN"

    def test_patient_middle_name(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient.middle_name == "WILLIAM"

    def test_patient_full_name(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient.full_name == "DOE, JOHN WILLIAM"

    def test_patient_dob(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient.date_of_birth == "19850415"

    def test_patient_sex(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.patient.sex == "M"

    def test_visit_extracted(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.visit is not None

    def test_visit_patient_class(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.visit.patient_class == "I"

    def test_visit_number(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.visit.visit_number == "VISIT001"

    def test_evn_segment_present(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.get_segment("EVN") is not None

    def test_raw_message_preserved(self, parsed_adt_a01: HL7Message, raw_adt_a01: str):
        assert parsed_adt_a01.raw == raw_adt_a01

    def test_no_orders(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.orders == []

    def test_no_results(self, parsed_adt_a01: HL7Message):
        assert parsed_adt_a01.results == []


# ─────────────────────────────────────────────────────────────────────────────
# ADT^A03 — Discharge message
# ─────────────────────────────────────────────────────────────────────────────


class TestADTA03Parsing:
    def test_message_event_is_a03(self, parsed_adt_a03: HL7Message):
        assert parsed_adt_a03.message_event == "A03"

    def test_message_id(self, parsed_adt_a03: HL7Message):
        assert parsed_adt_a03.message_id == "MSG000002"

    def test_discharge_datetime_in_visit(self, parsed_adt_a03: HL7Message):
        # PV1-45 contains the discharge time in the A03 fixture
        assert parsed_adt_a03.visit is not None
        assert parsed_adt_a03.visit.discharge_datetime == "20230616090000"


# ─────────────────────────────────────────────────────────────────────────────
# ORM^O01 — Order message
# ─────────────────────────────────────────────────────────────────────────────


class TestORMO01Parsing:
    def test_message_type_is_orm(self, parsed_orm_o01: HL7Message):
        assert parsed_orm_o01.message_type == MessageType.ORM

    def test_message_event_is_o01(self, parsed_orm_o01: HL7Message):
        assert parsed_orm_o01.message_event == "O01"

    def test_one_order_extracted(self, parsed_orm_o01: HL7Message):
        assert len(parsed_orm_o01.orders) == 1

    def test_order_control_is_new(self, parsed_orm_o01: HL7Message):
        assert parsed_orm_o01.orders[0].order_control == "NW"

    def test_placer_order_number(self, parsed_orm_o01: HL7Message):
        assert parsed_orm_o01.orders[0].placer_order_number == "PLAC001"

    def test_universal_service_id_contains_cbc(self, parsed_orm_o01: HL7Message):
        assert "1556-0" in parsed_orm_o01.orders[0].universal_service_id

    def test_no_obx_results(self, parsed_orm_o01: HL7Message):
        assert parsed_orm_o01.results == []


# ─────────────────────────────────────────────────────────────────────────────
# ORU^R01 — Observation Result message
# ─────────────────────────────────────────────────────────────────────────────


class TestORUR01Parsing:
    def test_message_type_is_oru(self, parsed_oru_r01: HL7Message):
        assert parsed_oru_r01.message_type == MessageType.ORU

    def test_message_event_is_r01(self, parsed_oru_r01: HL7Message):
        assert parsed_oru_r01.message_event == "R01"

    def test_eight_results_extracted(self, parsed_oru_r01: HL7Message):
        assert len(parsed_oru_r01.results) == 8

    def test_first_result_is_wbc(self, parsed_oru_r01: HL7Message):
        result = parsed_oru_r01.results[0]
        assert "6690-2" in result.observation_identifier
        assert result.observation_value == "7.5"
        assert result.units == "K/uL"

    def test_all_results_are_normal(self, parsed_oru_r01: HL7Message):
        for result in parsed_oru_r01.results:
            assert not result.is_abnormal

    def test_result_status_is_final(self, parsed_oru_r01: HL7Message):
        for result in parsed_oru_r01.results:
            assert result.result_status == "F"

    def test_get_all_segments_obx(self, parsed_oru_r01: HL7Message):
        obx_segs = parsed_oru_r01.get_all_segments("OBX")
        assert len(obx_segs) == 8


# ─────────────────────────────────────────────────────────────────────────────
# HL7 datetime parsing
# ─────────────────────────────────────────────────────────────────────────────


class TestHL7DatetimeParsing:
    @pytest.mark.parametrize("hl7_str, expected", [
        ("20230615143022", datetime(2023, 6, 15, 14, 30, 22)),
        ("202306151430",   datetime(2023, 6, 15, 14, 30)),
        ("20230615",       datetime(2023, 6, 15)),
        ("20230615143022-0500", datetime(2023, 6, 15, 14, 30, 22)),  # TZ stripped
    ])
    def test_valid_formats(self, hl7_str: str, expected: datetime):
        result = HL7Parser._parse_hl7_datetime(hl7_str)
        assert result == expected

    def test_empty_string_returns_none(self):
        assert HL7Parser._parse_hl7_datetime("") is None

    def test_invalid_string_returns_none(self):
        assert HL7Parser._parse_hl7_datetime("NOTADATE") is None

    def test_none_input_returns_none(self):
        assert HL7Parser._parse_hl7_datetime(None) is None  # type: ignore[arg-type]


# ─────────────────────────────────────────────────────────────────────────────
# Unknown message type
# ─────────────────────────────────────────────────────────────────────────────


class TestUnknownMessageType:
    def test_unknown_type_is_enum_unknown(self, parser: HL7Parser):
        raw = (
            "MSH|^~\\&|APP|FAC|APP2|FAC2|20230101120000||XYZ^Z01|MSG999|P|2.5\r"
            "PID|1||MRN999\r"
        )
        msg = parser.parse(raw)
        assert msg.message_type == MessageType.UNKNOWN
        assert msg.message_event == "Z01"
