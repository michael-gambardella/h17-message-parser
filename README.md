# HL7 Patient Message Parser & Routing Engine

A production-quality **HL7 v2.x** message processing system built in **Python** and **Perl** — demonstrating the exact stack used in enterprise healthcare integration platforms like athenaCoordinator.

The engine ingests raw HL7 messages, extracts every clinical segment into typed Python objects, routes messages by type to dedicated handlers, and persists the full audit trail to **PostgreSQL**.

---

## Architecture

```
Raw HL7 String (ADT, ORM, ORU)
         │
         ▼
┌─────────────────────────────────────────────┐
│              HL7Parser                      │
│                                             │
│  ┌─────────────────────┐                    │
│  │  Perl subprocess    │  hl7_segment_      │
│  │  (primary path)     │  extractor.pl      │
│  └──────────┬──────────┘                    │
│             │  JSON                         │
│  ┌──────────▼──────────┐                    │
│  │  Python fallback    │  pure-Python       │
│  │  (if Perl absent)   │  tokeniser         │
│  └──────────┬──────────┘                    │
│             │                               │
│  ┌──────────▼──────────────────────────┐    │
│  │    _assemble_message()              │    │
│  │    → HL7Message dataclass           │    │
│  │    → PatientInfo, VisitInfo, ...    │    │
│  └─────────────────────────────────────┘    │
└─────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────┐
│            MessageRouter                    │
│                                             │
│  message_type  →  handler                   │
│  ─────────────────────────                  │
│  ADT           →  ADTHandler                │
│  ORM           →  ORMHandler                │
│  ORU           →  ORUHandler                │
└─────────────────────────────────────────────┘
         │
         ▼
┌──────────────┬──────────────┬───────────────┐
│  ADTHandler  │  ORMHandler  │  ORUHandler   │
│              │              │               │
│  Admits      │  Lab orders  │  Results +    │
│  Discharges  │  Radiology   │  critical     │
│  Transfers   │  orders      │  flag alerts  │
└──────┬───────┴──────┬───────┴───────┬───────┘
       │              │               │
       └──────────────▼───────────────┘
                      │
                      ▼
         ┌────────────────────────┐
         │  HL7MessageRepository  │
         │  (SQLAlchemy + PG)     │
         │                        │
         │  hl7_messages table    │
         │  ├── raw_message TEXT  │
         │  ├── parsed_payload    │
         │  │   JSONB             │
         │  └── processing_status │
         └────────────────────────┘
```

### Design Principles

| Principle | Implementation |
|-----------|----------------|
| **Separation of concerns** | Parser, Router, Handler, and Storage layers are fully decoupled — each has one job |
| **Perl/Python interop** | Perl handles low-level HL7 tokenisation; Python owns orchestration and business logic |
| **Graceful degradation** | Parser falls back to pure Python if Perl is unavailable — no hard dependency |
| **Typed domain model** | All HL7 data flows through `dataclass` objects — no raw dicts at the boundary |
| **Audit trail** | Every message (raw + processed) is persisted with full metadata for compliance |
| **Testability** | Each layer is independently testable; storage tests use SQLite — no Postgres needed |

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Legacy interop** | Perl 5 (`hl7_segment_extractor.pl`) |
| **Orchestration** | Python 3.11+ |
| **Domain model** | `dataclasses`, `typing`, `enum` |
| **ORM** | SQLAlchemy 2.0 (mapped columns, Declarative Base) |
| **Database** | PostgreSQL 15 (JSONB payload, partial indexes) |
| **Containerisation** | Docker Compose |
| **Testing** | pytest, pytest-cov, pytest-mock |
| **Packaging** | Hatchling / pyproject.toml (PEP 517) |

---

## Supported Message Types

| Type | Event | Description |
|------|-------|-------------|
| **ADT** | A01 | Admit / Visit Notification |
| **ADT** | A02 | Transfer a Patient |
| **ADT** | A03 | Discharge / End Visit |
| **ADT** | A04 | Register a Patient |
| **ADT** | A08 | Update Patient Information |
| **ORM** | O01 | General Order (lab, radiology, medication) |
| **ORU** | R01 | Unsolicited Observation Result |

---

## Project Structure

```
h17-message-router/
├── perl/
│   └── hl7_segment_extractor.pl   # Perl: raw HL7 tokenisation → JSON
│
├── src/hl7_router/
│   ├── models/
│   │   └── hl7_message.py         # Typed dataclasses (HL7Message, PatientInfo, …)
│   ├── parser/
│   │   └── hl7_parser.py          # Perl subprocess + pure-Python fallback
│   ├── router/
│   │   └── message_router.py      # Dispatcher keyed by MessageType enum
│   ├── handlers/
│   │   ├── base_handler.py        # Abstract base; enforces HandlerResult contract
│   │   ├── adt_handler.py         # ADT: demographics, visit, event metadata
│   │   ├── orm_handler.py         # ORM: orders, order-control codes
│   │   └── oru_handler.py         # ORU: results, critical-flag enrichment
│   └── storage/
│       ├── models.py              # SQLAlchemy ORM (hl7_messages table)
│       └── repository.py         # Repository pattern: save / query operations
│
├── tests/
│   ├── fixtures/
│   │   ├── adt_a01.hl7            # Realistic admit message
│   │   ├── adt_a03.hl7            # Realistic discharge message
│   │   ├── orm_o01.hl7            # Lab order with LOINC code
│   │   └── oru_r01.hl7            # CBC panel (8 OBX result segments)
│   ├── conftest.py                # Shared fixtures (parser, messages, SQLite repo)
│   ├── test_parser.py             # 30+ parser and segment accessor tests
│   ├── test_router.py             # Router registration, dispatch, error tests
│   ├── test_handlers.py           # Handler payload validation, critical alerts
│   └── test_storage.py            # Persistence, upsert, query, end-to-end tests
│
├── scripts/
│   └── init_db.sql                # Idempotent PostgreSQL schema (indexes, comments)
│
├── docker-compose.yml             # PostgreSQL 15 with health-check
├── pyproject.toml                 # PEP 517 packaging + pytest / coverage config
├── Makefile                       # Dev workflow shortcuts
└── .env.example                   # Environment variable template
```

---

## Quick Start

### Prerequisites

- Python 3.11+
- Docker & Docker Compose (for PostgreSQL)
- Perl 5.10+ — optional; parser falls back to pure Python if absent
  - Windows: [Strawberry Perl](https://strawberryperl.com/)
  - macOS: `brew install perl`
  - Linux: `sudo apt install perl`
- Perl `JSON` module: `cpan JSON` (or `cpanm JSON`)

### 1. Clone and install

```bash
git clone https://github.com/YOUR_USERNAME/h17-message-router.git
cd h17-message-router
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make dev-install     # pip install -e ".[dev]"
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your preferred credentials (defaults work with docker-compose)
```

### 3. Start PostgreSQL

```bash
make db-up
# Waits for the health-check to pass before returning
```

### 4. Run the test suite

```bash
make test
# All tests run against in-memory SQLite — no live database required
```

```
collected 60 items

tests/test_parser.py    ..........................   PASSED
tests/test_router.py    ..................           PASSED
tests/test_handlers.py  ................            PASSED
tests/test_storage.py   ................            PASSED

---------- coverage: 94% ----------
```

---

## Usage Example

```python
from hl7_router.parser import HL7Parser
from hl7_router.router import MessageRouter
from hl7_router.handlers import ADTHandler, ORMHandler, ORUHandler
from hl7_router.models import MessageType
from hl7_router.storage import HL7MessageRepository

# ── 1. Initialise components ──────────────────────────────────────────────────
parser = HL7Parser()           # uses Perl if available, else Python fallback
repo   = HL7MessageRepository("postgresql://hl7user:hl7pass@localhost:5432/hl7db")
repo.create_tables()

router = MessageRouter()
router.register(MessageType.ADT, ADTHandler())
router.register(MessageType.ORM, ORMHandler())
router.register(MessageType.ORU, ORUHandler())

# ── 2. Process a raw HL7 message ──────────────────────────────────────────────
raw_hl7 = (
    "MSH|^~\\&|EMR|HOSPITAL|LAB|LAB|20230615143022||ADT^A01|MSG001|P|2.5\r"
    "EVN|A01|20230615143022\r"
    "PID|1||MRN12345^^^HOSPITAL^MR||DOE^JOHN^W||19850415|M\r"
    "PV1|1|I|3N^301^A|E|||DR999^HOUSE^GREGORY|||MED\r"
)

message = parser.parse(raw_hl7)

print(message.type_event)          # "ADT^A01"
print(message.patient.full_name)   # "DOE, JOHN W"
print(message.visit.patient_class) # "I"  (Inpatient)

# ── 3. Route to handler ───────────────────────────────────────────────────────
result = router.route(message)

print(result.status)               # "success"
print(result.payload["event_description"])  # "Admit / Visit Notification"

# ── 4. Persist to PostgreSQL ──────────────────────────────────────────────────
record = repo.save(message, result)
print(record.message_id)           # "MSG001"

# ── 5. Query ──────────────────────────────────────────────────────────────────
adt_records = repo.get_by_type("ADT", limit=20)
recent      = repo.get_recent(limit=10)
errors      = repo.get_errors()
```

---

## HL7 Background

[HL7 v2.x](https://www.hl7.org/implement/standards/product_brief.cfm?product_id=185) is the dominant messaging standard in healthcare IT, used in **95%+ of US hospitals** for real-time clinical data exchange.

**Message anatomy:**
```
MSH|^~\&|SEND_APP|SEND_FAC|RECV_APP|RECV_FAC|20230615143022||ADT^A01|MSG001|P|2.5
│   ││││   │         │        │         │        │                  │   │      │  │
│   ││││   │         │        │         │        │                  │   │      │  └─ HL7 version
│   ││││   │         │        │         │        │                  │   │      └──── processing ID
│   ││││   │         │        │         │        │                  │   └─────────── message control ID (unique)
│   ││││   │         │        │         │        │                  └─────────────── message type ^ event
│   ││││   │         │        │         │        └────────────────────────────────── timestamp
│   ││││   │         │        │         └─────────────────────────────────────────── receiving facility
│   ││││   │         │        └───────────────────────────────────────────────────── receiving application
│   ││││   │         └────────────────────────────────────────────────────────────── sending facility
│   ││││   └──────────────────────────────────────────────────────────────────────── sending application
│   ││││
│   │││└─ subcomponent separator (&)
│   ││└── escape character (\)
│   │└─── repetition separator (~)
│   └──── component separator (^)
└──────── field separator (|)  ← MSH-1
```

**Segment types used in this project:**

| Segment | Name | Purpose |
|---------|------|---------|
| **MSH** | Message Header | Routing metadata, version, timestamps |
| **EVN** | Event Type | Event code and operator ID |
| **PID** | Patient Identification | Demographics, MRN, DOB, address |
| **PV1** | Patient Visit | Location, admission type, attending doctor |
| **ORC** | Common Order | Order control code, placer/filler numbers |
| **OBR** | Observation Request | Test ordered, ordering provider |
| **OBX** | Observation/Result | Individual result values with LOINC codes |

---

## Why Perl?

Enterprise healthcare platforms (including athenaHealth's COCore) use **Perl** extensively for HL7 processing — it was the dominant scripting language when most clinical integration engines were built in the 1990s–2000s.

The Perl script (`hl7_segment_extractor.pl`) demonstrates:
- Correct HL7 encoding-character derivation from MSH bytes 3–7
- Proper CR-terminated segment splitting
- MSH-1 placeholder injection for 1-based field indexing
- JSON output for clean Python interop

The Python parser calls Perl via `subprocess`, reads the JSON, and builds typed domain objects — exactly how a modernisation effort would wrap legacy Perl logic without rewriting it all at once.

---

## Development

```bash
make test        # run pytest suite
make test-cov    # run with HTML coverage report → htmlcov/index.html
make db-up       # start PostgreSQL container
make db-down     # stop containers (data preserved)
make db-reset    # destroy volume and recreate from scratch
make clean       # remove __pycache__, .pytest_cache, build artefacts
```

---

## Extending the Router

Adding support for a new message type takes three steps:

```python
# 1. Add to the MessageType enum (models/hl7_message.py)
class MessageType(str, Enum):
    MFN = "MFN"   # Master Files Notification

# 2. Implement the handler (handlers/mfn_handler.py)
class MFNHandler(BaseHandler):
    def handle(self, message: HL7Message) -> HandlerResult:
        payload = { ... }
        return self._make_result(message, payload)

# 3. Register with the router
router.register(MessageType.MFN, MFNHandler())
```

No changes required to the parser, router core, or storage layer.

---

## License

MIT — free to use, modify, and distribute.
