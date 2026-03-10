"""
conftest.py — Shared pytest fixtures for the HL7 message router test suite.

Fixtures are organised in three tiers:

1. **Raw HL7 strings** — loaded from the fixtures/ directory; these are the
   ground truth inputs for all parsing tests.
2. **Parsed HL7Message objects** — produced by running the parser over the
   raw strings with Perl disabled (deterministic, no external dependency).
3. **Infrastructure mocks** — in-memory SQLite database and mock handler/repo
   objects for unit tests that should not touch PostgreSQL.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from hl7_router.handlers.adt_handler import ADTHandler
from hl7_router.handlers.orm_handler import ORMHandler
from hl7_router.handlers.oru_handler import ORUHandler
from hl7_router.models.hl7_message import HL7Message, MessageType
from hl7_router.parser.hl7_parser import HL7Parser
from hl7_router.router.message_router import MessageRouter
from hl7_router.storage.models import Base
from hl7_router.storage.repository import HL7MessageRepository

# Absolute path to the tests/fixtures/ directory
FIXTURES_DIR = Path(__file__).parent / "fixtures"

# ── Raw HL7 fixture strings ───────────────────────────────────────────────────


def _load_fixture(filename: str) -> str:
    """Read a .hl7 fixture file and return its contents as a string."""
    return (FIXTURES_DIR / filename).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def raw_adt_a01() -> str:
    """Raw HL7 ADT^A01 (Admit) message string."""
    return _load_fixture("adt_a01.hl7")


@pytest.fixture(scope="session")
def raw_adt_a03() -> str:
    """Raw HL7 ADT^A03 (Discharge) message string."""
    return _load_fixture("adt_a03.hl7")


@pytest.fixture(scope="session")
def raw_orm_o01() -> str:
    """Raw HL7 ORM^O01 (Order) message string."""
    return _load_fixture("orm_o01.hl7")


@pytest.fixture(scope="session")
def raw_oru_r01() -> str:
    """Raw HL7 ORU^R01 (Result) message string."""
    return _load_fixture("oru_r01.hl7")


# ── Parser (Perl disabled — pure Python, no external dependency) ──────────────


@pytest.fixture(scope="session")
def parser() -> HL7Parser:
    """HL7Parser with Perl disabled — pure-Python path, fully deterministic."""
    return HL7Parser(use_perl=False)


# ── Parsed HL7Message fixtures ────────────────────────────────────────────────


@pytest.fixture(scope="session")
def parsed_adt_a01(parser: HL7Parser, raw_adt_a01: str) -> HL7Message:
    """Parsed HL7Message for the ADT^A01 fixture."""
    return parser.parse(raw_adt_a01)


@pytest.fixture(scope="session")
def parsed_adt_a03(parser: HL7Parser, raw_adt_a03: str) -> HL7Message:
    """Parsed HL7Message for the ADT^A03 fixture."""
    return parser.parse(raw_adt_a03)


@pytest.fixture(scope="session")
def parsed_orm_o01(parser: HL7Parser, raw_orm_o01: str) -> HL7Message:
    """Parsed HL7Message for the ORM^O01 fixture."""
    return parser.parse(raw_orm_o01)


@pytest.fixture(scope="session")
def parsed_oru_r01(parser: HL7Parser, raw_oru_r01: str) -> HL7Message:
    """Parsed HL7Message for the ORU^R01 fixture."""
    return parser.parse(raw_oru_r01)


# ── Handlers ──────────────────────────────────────────────────────────────────


@pytest.fixture
def adt_handler() -> ADTHandler:
    return ADTHandler()


@pytest.fixture
def orm_handler() -> ORMHandler:
    return ORMHandler()


@pytest.fixture
def oru_handler() -> ORUHandler:
    return ORUHandler()


# ── Router ────────────────────────────────────────────────────────────────────


@pytest.fixture
def router(adt_handler: ADTHandler, orm_handler: ORMHandler, oru_handler: ORUHandler) -> MessageRouter:
    """Fully wired MessageRouter with all three handlers registered."""
    r = MessageRouter()
    r.register(MessageType.ADT, adt_handler)
    r.register(MessageType.ORM, orm_handler)
    r.register(MessageType.ORU, oru_handler)
    return r


# ── In-memory SQLite repository (no PostgreSQL required) ─────────────────────


@pytest.fixture
def sqlite_repo() -> HL7MessageRepository:
    """
    HL7MessageRepository backed by an in-memory SQLite database.

    SQLite is used for storage unit tests so that no PostgreSQL server is
    required in the CI environment.  The schema is created fresh per test
    function (function scope).

    The model uses ``JSON().with_variant(JSONB(), "postgresql")`` so SQLite
    sees a standard JSON column while PostgreSQL gets native JSONB.
    The partial index (``postgresql_where``) is silently ignored by SQLite.
    """
    repo = HL7MessageRepository("sqlite:///:memory:")
    repo.create_tables()
    return repo
