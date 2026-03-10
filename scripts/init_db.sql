-- HL7 Message Router — PostgreSQL Schema Initialisation
-- Idempotent: safe to run multiple times against an existing database.
-- Applied automatically by docker-entrypoint-initdb.d on first container start.

-- ── Extension ─────────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "pgcrypto";   -- for gen_random_uuid() if needed

-- ── Table: hl7_messages ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS hl7_messages (
    -- MSH-10 message control ID — natural PK used in HL7 for deduplication
    message_id              VARCHAR(64)   PRIMARY KEY,

    -- Message type / event (MSH-9, e.g. 'ADT' / 'A01')
    message_type            VARCHAR(16)   NOT NULL,
    message_event           VARCHAR(16)   NOT NULL,

    -- Routing metadata from MSH
    sending_application     VARCHAR(128),
    sending_facility        VARCHAR(128),
    receiving_application   VARCHAR(128),
    receiving_facility      VARCHAR(128),

    -- Timestamps
    message_datetime        TIMESTAMP,                          -- MSH-7
    processed_at            TIMESTAMP,                          -- handler completion
    created_at              TIMESTAMP NOT NULL DEFAULT NOW(),   -- insert time

    -- HL7 version string (MSH-12)
    hl7_version             VARCHAR(16),

    -- Full raw HL7 payload for audit / replay
    raw_message             TEXT          NOT NULL,

    -- Structured JSON output produced by the handler
    parsed_payload          JSONB,

    -- Processing metadata
    handler_name            VARCHAR(64),
    processing_status       VARCHAR(16)   NOT NULL DEFAULT 'success'
                                CHECK (processing_status IN ('success', 'error', 'skipped')),
    error_message           TEXT
);

-- ── Indexes ───────────────────────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS ix_hl7_messages_type_event
    ON hl7_messages (message_type, message_event);

CREATE INDEX IF NOT EXISTS ix_hl7_messages_created_at
    ON hl7_messages (created_at DESC);

CREATE INDEX IF NOT EXISTS ix_hl7_messages_status
    ON hl7_messages (processing_status)
    WHERE processing_status != 'success';   -- partial index for error triage

-- GIN index for fast JSONB payload queries
CREATE INDEX IF NOT EXISTS ix_hl7_messages_payload_gin
    ON hl7_messages USING GIN (parsed_payload);

-- ── Comment annotations ───────────────────────────────────────────────────────
COMMENT ON TABLE  hl7_messages IS
    'Audit log of every HL7 v2.x message processed by the routing engine.';
COMMENT ON COLUMN hl7_messages.message_id IS
    'MSH-10 message control ID — used for idempotent upserts.';
COMMENT ON COLUMN hl7_messages.raw_message IS
    'Original HL7 payload stored verbatim for replay and audit purposes.';
COMMENT ON COLUMN hl7_messages.parsed_payload IS
    'JSONB blob containing the handler-specific structured output.';
