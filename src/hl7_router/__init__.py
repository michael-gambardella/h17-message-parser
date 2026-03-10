"""
hl7_router — HL7 v2.x Patient Message Parser & Routing Engine.

Package structure
-----------------
models/     Typed dataclasses for the HL7 domain model.
parser/     Raw message parsing (Perl subprocess + Python fallback).
router/     Message-type dispatcher.
handlers/   Per-message-type processing logic (ADT, ORM, ORU).
storage/    PostgreSQL persistence via SQLAlchemy.
"""
