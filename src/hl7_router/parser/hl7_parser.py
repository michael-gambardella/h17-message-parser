"""
hl7_parser.py — HL7 v2.x message parser.

Architecture
------------
Raw HL7 string
    → [Perl subprocess]  hl7_segment_extractor.pl  (JSON output)
    → [Python]           _build_message_from_perl_data()
    → HL7Message

If Perl is unavailable (not on PATH, script missing, or timeout), the parser
transparently falls back to a pure-Python tokeniser that handles all standard
HL7 v2.x encoding characters.

This dual-path design mirrors real healthcare integration middleware, where
legacy Perl tooling and modern Python services coexist.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models.hl7_message import (
    HL7Message,
    HL7Segment,
    MessageType,
    ObservationResult,
    OrderInfo,
    PatientInfo,
    VisitInfo,
)

logger = logging.getLogger(__name__)

# Absolute path to the companion Perl script (relative to this file's location)
_PERL_SCRIPT = (
    Path(__file__).resolve().parents[4] / "perl" / "hl7_segment_extractor.pl"
)


# ── Exception ─────────────────────────────────────────────────────────────────


class HL7ParseError(Exception):
    """Raised when an HL7 message cannot be parsed (malformed or empty)."""


# ── Parser ────────────────────────────────────────────────────────────────────


class HL7Parser:
    """
    HL7 v2.x message parser with Perl-backed segment extraction.

    Primary path
    ~~~~~~~~~~~~
    The parser spawns ``perl/hl7_segment_extractor.pl`` as a subprocess,
    passing the raw HL7 message on stdin and reading compact JSON from stdout.
    This demonstrates Perl/Python interoperability as used in enterprise
    healthcare integration platforms.

    Fallback path
    ~~~~~~~~~~~~~
    If Perl is not available (``shutil.which("perl")`` returns None), the
    script is missing, or the subprocess fails/times out, the parser
    seamlessly switches to a pure-Python tokeniser that splits on the
    standard HL7 delimiters (``|``, ``^``, ``~``).

    Args:
        perl_script_path: Override the default Perl script location.
        use_perl:         Set to False to always use the Python fallback.
        perl_timeout:     Subprocess timeout in seconds (default 10).

    Example::

        parser = HL7Parser()
        message = parser.parse(raw_hl7_string)
        print(message.type_event)        # "ADT^A01"
        print(message.patient.full_name) # "DOE, John William"
    """

    def __init__(
        self,
        perl_script_path: Optional[Path] = None,
        use_perl: bool = True,
        perl_timeout: int = 10,
    ) -> None:
        self._perl_script = perl_script_path or _PERL_SCRIPT
        self._perl_timeout = perl_timeout
        self._perl_available = (
            use_perl
            and shutil.which("perl") is not None
            and self._perl_script.exists()
        )

        if use_perl and shutil.which("perl") is None:
            logger.warning(
                "Perl executable not found on PATH. "
                "The HL7 parser will use the pure-Python fallback. "
                "Install Perl (https://www.perl.org/get.html) to enable "
                "the full Perl-based segment extractor."
            )
        elif use_perl and not self._perl_script.exists():
            logger.warning(
                "Perl script not found at '%s'. Using Python fallback.",
                self._perl_script,
            )

    # ── Public API ─────────────────────────────────────────────────────────────

    def parse(self, raw_message: str) -> HL7Message:
        """
        Parse a raw HL7 v2.x message string into a typed :class:`HL7Message`.

        The method normalises line endings, validates that the message begins
        with an MSH segment, then delegates to either the Perl subprocess or
        the pure-Python tokeniser.

        Args:
            raw_message: Full HL7 message as a string.  Segment terminators
                         may be ``\\r``, ``\\n``, or ``\\r\\n``.

        Returns:
            A fully populated :class:`~hl7_router.models.HL7Message`.

        Raises:
            HL7ParseError: If the message is empty, has no MSH segment, or
                           the parsing pipeline fails unrecoverably.
        """
        if not raw_message or not raw_message.strip():
            raise HL7ParseError("Cannot parse an empty HL7 message.")

        if self._perl_available:
            return self._parse_via_perl(raw_message)
        return self._parse_python(raw_message)

    # ── Perl path ──────────────────────────────────────────────────────────────

    def _parse_via_perl(self, raw_message: str) -> HL7Message:
        """
        Spawn the Perl segment extractor, parse its JSON output, and build
        an :class:`HL7Message` from the result.

        Falls back to :meth:`_parse_python` on any subprocess or JSON error.
        """
        try:
            proc = subprocess.run(
                ["perl", str(self._perl_script)],
                input=raw_message.encode("utf-8"),
                capture_output=True,
                timeout=self._perl_timeout,
            )
            if proc.returncode != 0:
                stderr = proc.stderr.decode("utf-8", errors="replace").strip()
                logger.warning(
                    "Perl extractor returned exit code %d: %s — "
                    "falling back to Python parser.",
                    proc.returncode,
                    stderr,
                )
                return self._parse_python(raw_message)

            perl_data: dict = json.loads(proc.stdout.decode("utf-8"))
            return self._build_message_from_perl_data(perl_data, raw_message)

        except subprocess.TimeoutExpired:
            logger.warning(
                "Perl extractor timed out after %ds — using Python fallback.",
                self._perl_timeout,
            )
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
            logger.warning(
                "Perl parse failure (%s: %s) — using Python fallback.",
                type(exc).__name__,
                exc,
            )

        return self._parse_python(raw_message)

    def _build_message_from_perl_data(
        self, perl_data: dict, raw_message: str
    ) -> HL7Message:
        """
        Convert the Perl extractor's JSON output into the Python segment index
        and then call :meth:`_assemble_message`.

        The Perl output uses the structure::

            {
              "segments": [
                {"segment_id": "MSH", "fields": [{"raw": "MSH"}, ...]},
                ...
              ]
            }
        """
        segments: dict[str, list[HL7Segment]] = {}

        for seg_data in perl_data.get("segments", []):
            seg_id: str = seg_data["segment_id"]
            # Reconstruct flat string fields from Perl's parsed structure
            fields = [f["raw"] for f in seg_data.get("fields", [])]
            segment = HL7Segment(segment_id=seg_id, fields=fields)
            segments.setdefault(seg_id, []).append(segment)

        return self._assemble_message(segments, raw_message)

    # ── Python fallback ────────────────────────────────────────────────────────

    def _parse_python(self, raw_message: str) -> HL7Message:
        """
        Pure-Python HL7 v2.x tokeniser — no external dependencies.

        Derives the field separator from MSH byte 3, splits each segment on
        that separator, and constructs the full segment index.  Component and
        repetition parsing is deferred to :class:`HL7Segment` accessors.
        """
        # Normalise segment terminators to CR
        normalised = raw_message.replace("\r\n", "\r").replace("\n", "\r")
        raw_segments = [s for s in normalised.split("\r") if s.strip()]

        if not raw_segments:
            raise HL7ParseError("No segments found in message.")

        if not raw_segments[0].startswith("MSH"):
            raise HL7ParseError(
                f"Invalid HL7 message: first segment must be MSH, "
                f"got '{raw_segments[0][:20]!r}'."
            )

        # Derive field separator from MSH byte 3 (almost always '|')
        msh_raw = raw_segments[0]
        field_sep = msh_raw[3] if len(msh_raw) > 3 else "|"

        segments: dict[str, list[HL7Segment]] = {}

        for raw_seg in raw_segments:
            if not raw_seg.strip():
                continue

            raw_fields = raw_seg.split(field_sep)
            seg_id = raw_fields[0]

            # MSH: insert a placeholder at index 1 so that fields[N] == MSH-N
            # After split: raw_fields = ["MSH", "^~\\&", "SEND_APP", ...]
            # We insert field_sep as fields[1] so fields[1]=="MSH-1 separator"
            if seg_id == "MSH":
                raw_fields.insert(1, field_sep)

            segment = HL7Segment(segment_id=seg_id, fields=raw_fields)
            segments.setdefault(seg_id, []).append(segment)

        return self._assemble_message(segments, raw_message)

    # ── Message assembly ───────────────────────────────────────────────────────

    def _assemble_message(
        self,
        segments: dict[str, list[HL7Segment]],
        raw_message: str,
    ) -> HL7Message:
        """
        Build the final :class:`HL7Message` from the segment index.

        Extracts MSH header fields, determines message type and event, then
        calls segment-specific extractors for PID, PV1, ORC/OBR, and OBX.
        """
        msh_list = segments.get("MSH", [])
        if not msh_list:
            raise HL7ParseError("MSH segment missing from parsed output.")

        msh = msh_list[0]

        # ── MSH header fields (1-based per HL7 spec) ──────────────────────────
        # msh.fields[0]  = "MSH"      (segment ID)
        # msh.fields[1]  = "|"        (MSH-1: field separator, synthetic)
        # msh.fields[2]  = "^~\\&"    (MSH-2: encoding characters)
        # msh.fields[3]  = "SEND_APP" (MSH-3)
        # ...
        # msh.fields[9]  = "ADT^A01"  (MSH-9: message type)
        # msh.fields[10] = "MSG001"   (MSH-10: message control ID)
        # msh.fields[12] = "2.5"      (MSH-12: HL7 version)

        raw_type = msh.get_field(9)          # e.g. "ADT^A01"
        type_parts = raw_type.split("^")
        msg_type_str = type_parts[0] if type_parts else ""
        msg_event = type_parts[1] if len(type_parts) > 1 else ""

        try:
            message_type = MessageType(msg_type_str)
        except ValueError:
            logger.warning(
                "Unrecognised message type '%s'; treating as UNKNOWN.", msg_type_str
            )
            message_type = MessageType.UNKNOWN

        message = HL7Message(
            message_id=msh.get_field(10),
            message_type=message_type,
            message_event=msg_event,
            sending_application=msh.get_field(3),
            sending_facility=msh.get_field(4),
            receiving_application=msh.get_field(5),
            receiving_facility=msh.get_field(6),
            timestamp=self._parse_hl7_datetime(msh.get_field(7)),
            version=msh.get_field(12),
            segments=segments,
            raw=raw_message,
        )

        # Enrich with typed sub-objects from common segments
        message.patient = self._extract_patient(segments)
        message.visit = self._extract_visit(segments)
        message.orders = self._extract_orders(segments)
        message.results = self._extract_results(segments)

        return message

    # ── Segment extractors ─────────────────────────────────────────────────────

    @staticmethod
    def _extract_patient(
        segments: dict[str, list[HL7Segment]],
    ) -> Optional[PatientInfo]:
        """Extract :class:`PatientInfo` from the first PID segment, or None."""
        pid_list = segments.get("PID", [])
        if not pid_list:
            return None
        pid = pid_list[0]

        # PID-5: patient name encoded as "Last^First^Middle^Suffix^Prefix"
        name_parts = pid.get_field(5).split("^")
        last = name_parts[0] if len(name_parts) > 0 else ""
        first = name_parts[1] if len(name_parts) > 1 else ""
        middle = name_parts[2] if len(name_parts) > 2 else ""

        # PID-2 is deprecated; PID-3 is the current patient identifier list.
        # Use PID-2 if populated, otherwise fall back to the first component
        # of PID-3 (the ID number, e.g. the MRN).
        pid2 = pid.get_field(2)
        pid3_raw = pid.get_field(3)
        primary_id = pid2 if pid2 else pid3_raw.split("^")[0]

        return PatientInfo(
            patient_id=primary_id,
            patient_id_list=([pid3_raw] if pid3_raw else []),
            last_name=last,
            first_name=first,
            middle_name=middle,
            date_of_birth=pid.get_field(7) or None,
            sex=pid.get_field(8),
            address=pid.get_field(11),
            phone_home=pid.get_field(13),
            account_number=pid.get_field(18),
            ssn=pid.get_field(19),
        )

    @staticmethod
    def _extract_visit(
        segments: dict[str, list[HL7Segment]],
    ) -> Optional[VisitInfo]:
        """Extract :class:`VisitInfo` from the first PV1 segment, or None."""
        pv1_list = segments.get("PV1", [])
        if not pv1_list:
            return None
        pv1 = pv1_list[0]

        return VisitInfo(
            patient_class=pv1.get_field(2),
            assigned_location=pv1.get_field(3),
            admission_type=pv1.get_field(4),
            attending_doctor=pv1.get_field(7),
            visit_number=pv1.get_field(19),
            admit_datetime=pv1.get_field(44) or None,
            discharge_datetime=pv1.get_field(45) or None,
        )

    @staticmethod
    def _extract_orders(
        segments: dict[str, list[HL7Segment]],
    ) -> list[OrderInfo]:
        """
        Extract :class:`OrderInfo` objects by pairing ORC and OBR segments.

        ORC and OBR segments appear in matched pairs in ORM messages.
        We zip them by index; either list may be longer — the shorter list
        simply contributes empty fields for the extra entries.
        """
        orders: list[OrderInfo] = []
        orc_list = segments.get("ORC", [])
        obr_list = segments.get("OBR", [])
        count = max(len(orc_list), len(obr_list))

        for i in range(count):
            orc: Optional[HL7Segment] = orc_list[i] if i < len(orc_list) else None
            obr: Optional[HL7Segment] = obr_list[i] if i < len(obr_list) else None

            def _orc(idx: int) -> str:
                return orc.get_field(idx) if orc else ""

            def _obr(idx: int) -> str:
                return obr.get_field(idx) if obr else ""

            orders.append(
                OrderInfo(
                    order_control=_orc(1),
                    placer_order_number=_orc(2) or _obr(2),
                    filler_order_number=_orc(3) or _obr(3),
                    order_status=_orc(5),
                    ordering_provider=_orc(12),
                    universal_service_id=_obr(4),
                    requested_datetime=_obr(6) or None,
                    observation_datetime=_obr(7) or None,
                )
            )

        return orders

    @staticmethod
    def _extract_results(
        segments: dict[str, list[HL7Segment]],
    ) -> list[ObservationResult]:
        """Extract one :class:`ObservationResult` per OBX segment."""
        results: list[ObservationResult] = []
        for obx in segments.get("OBX", []):
            results.append(
                ObservationResult(
                    set_id=obx.get_field(1),
                    value_type=obx.get_field(2),
                    observation_identifier=obx.get_field(3),
                    observation_value=obx.get_field(5),
                    units=obx.get_field(6),
                    reference_range=obx.get_field(7),
                    abnormal_flags=obx.get_field(8),
                    result_status=obx.get_field(11),
                    observation_datetime=obx.get_field(14) or None,
                )
            )
        return results

    # ── Datetime helper ────────────────────────────────────────────────────────

    @staticmethod
    def _parse_hl7_datetime(hl7_dt: str) -> Optional[datetime]:
        """
        Parse an HL7 datetime string into a :class:`~datetime.datetime`.

        Supported formats (per HL7 v2.x Chapter 2):
            ``YYYYMMDDHHMMSS``  — full datetime
            ``YYYYMMDDHHMM``    — without seconds
            ``YYYYMMDD``        — date only

        Timezone offsets (``+HHMM`` or ``-HHMM``) are stripped before
        parsing; naive datetimes are returned.  Returns ``None`` for empty
        or unparseable values rather than raising.
        """
        if not hl7_dt:
            return None

        # Strip timezone offset (e.g. "20230615143022-0500")
        hl7_dt = hl7_dt.split("+")[0].split("-")[0].strip()

        # Dispatch by string length to avoid strptime's ambiguous greedy
        # parsing (e.g. "202306151430" matching %Y%m%d%H%M%S as 14:03:0).
        fmt_by_length: dict[int, str] = {
            14: "%Y%m%d%H%M%S",
            12: "%Y%m%d%H%M",
            8: "%Y%m%d",
        }
        fmt = fmt_by_length.get(len(hl7_dt))
        if fmt:
            try:
                return datetime.strptime(hl7_dt, fmt)
            except ValueError:
                pass

        # Fallback for non-standard lengths
        for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d"):
            try:
                return datetime.strptime(hl7_dt, fmt)
            except ValueError:
                continue

        logger.warning("Could not parse HL7 datetime string: %r", hl7_dt)
        return None
