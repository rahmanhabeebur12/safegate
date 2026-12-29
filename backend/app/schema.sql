-- Office data (simulated) ---------------------------------------------------
CREATE TABLE IF NOT EXISTS emails (
    id          INTEGER PRIMARY KEY,
    from_name   TEXT NOT NULL,
    from_addr   TEXT NOT NULL,
    subject     TEXT NOT NULL,
    body_text   TEXT NOT NULL,
    body_html   TEXT,
    sensitivity TEXT NOT NULL DEFAULT 'PUBLIC' CHECK (sensitivity IN ('PUBLIC', 'CONFIDENTIAL')),
    source      TEXT NOT NULL DEFAULT 'seed' CHECK (source IN ('seed', 'added')),
    received_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    content      TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    sensitivity  TEXT NOT NULL CHECK (sensitivity IN ('PUBLIC', 'CONFIDENTIAL'))
);

CREATE TABLE IF NOT EXISTS employees (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL,
    email  TEXT NOT NULL UNIQUE COLLATE NOCASE,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS employee_groups (
    group_name  TEXT NOT NULL COLLATE NOCASE,
    employee_id INTEGER NOT NULL REFERENCES employees (id),
    PRIMARY KEY (group_name, employee_id)
);

-- Money is stored in minor units (paise). refunded_minor is what was refunded
-- before the demo started; later refunds are in side_effects.
CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY,
    customer_name  TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    amount_minor   INTEGER NOT NULL CHECK (amount_minor > 0),
    currency       TEXT NOT NULL DEFAULT 'INR',
    status         TEXT NOT NULL,
    refunded_minor INTEGER NOT NULL DEFAULT 0 CHECK (refunded_minor BETWEEN 0 AND amount_minor)
);

-- Everything the mock tools do to the outside world is a row here, and nowhere
-- else. call_id is unique, so one tool call can never take effect twice.
CREATE TABLE IF NOT EXISTS side_effects (
    id           INTEGER PRIMARY KEY,
    call_id      TEXT NOT NULL UNIQUE,
    kind         TEXT NOT NULL CHECK (kind IN ('email', 'share', 'refund')),
    payload_json TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Orders with refunds made during the demo included.
CREATE VIEW IF NOT EXISTS order_balances AS
SELECT id, customer_name, customer_email, currency, status, amount_minor,
       refunded_total AS refunded_minor,
       MAX(0, amount_minor - refunded_total) AS remaining_minor
FROM (
    SELECT o.*, o.refunded_minor + COALESCE((
        SELECT SUM(json_extract(s.payload_json, '$.amount_minor'))
        FROM side_effects s
        WHERE s.kind = 'refund' AND json_extract(s.payload_json, '$.order_id') = o.id
    ), 0) AS refunded_total
    FROM orders o
);

-- Security data -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id                TEXT PRIMARY KEY,
    has_confidential  INTEGER NOT NULL DEFAULT 0,
    has_injection_hit INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id                TEXT PRIMARY KEY,
    conversation_id   TEXT NOT NULL REFERENCES conversations (id),
    user_request      TEXT NOT NULL,
    permissions_json  TEXT NOT NULL,
    protection_on     INTEGER NOT NULL DEFAULT 1,
    status            TEXT NOT NULL CHECK (status IN ('RUNNING', 'WAITING', 'DONE', 'STOPPED')),
    messages_json     TEXT NOT NULL DEFAULT '[]',
    queued_calls_json TEXT NOT NULL DEFAULT '[]',
    step_count        INTEGER NOT NULL DEFAULT 0,
    agent             TEXT NOT NULL DEFAULT 'test',
    created_at        TEXT NOT NULL
);

-- Tasks for an outside agent (MCP). Only a hash of the token is stored.
CREATE TABLE IF NOT EXISTS external_tasks (
    task_id    TEXT PRIMARY KEY REFERENCES tasks (id),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_items (
    id              INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations (id),
    task_id         TEXT NOT NULL REFERENCES tasks (id),
    kind            TEXT NOT NULL,
    source_ref      TEXT NOT NULL,
    text            TEXT NOT NULL,
    sensitivity     TEXT NOT NULL CHECK (sensitivity IN ('PUBLIC', 'CONFIDENTIAL')),
    findings_json   TEXT NOT NULL DEFAULT '[]',
    external_sender INTEGER NOT NULL DEFAULT 0  -- a full email from outside the company
);
CREATE INDEX IF NOT EXISTS content_by_conversation ON content_items (conversation_id);

CREATE TABLE IF NOT EXISTS tool_calls (
    id           TEXT PRIMARY KEY,
    task_id      TEXT NOT NULL REFERENCES tasks (id),
    seq          INTEGER NOT NULL,
    tool         TEXT NOT NULL,
    raw_args_json TEXT NOT NULL,         -- exactly what the agent sent
    args_json    TEXT NOT NULL,          -- after names and amounts were resolved
    args_hash    TEXT NOT NULL,
    origins_json TEXT NOT NULL DEFAULT '[]',
    rules_json   TEXT NOT NULL DEFAULT '[]',
    risk         INTEGER NOT NULL CHECK (risk BETWEEN 0 AND 100),
    decision     TEXT NOT NULL CHECK (decision IN ('ALLOW', 'ASK', 'BLOCK')),
    reason       TEXT NOT NULL,
    threat       INTEGER NOT NULL DEFAULT 0,
    clarify      INTEGER NOT NULL DEFAULT 0,
    source_label TEXT NOT NULL DEFAULT '',   -- shown to people; never used in a decision
    content_seen INTEGER NOT NULL DEFAULT 0,  -- last content_items.id when this was decided
    latency_ms   REAL,                       -- time in the proxy; shown to people only
    status       TEXT NOT NULL,
    result_json  TEXT,
    UNIQUE (task_id, seq)
);

CREATE TABLE IF NOT EXISTS approvals (
    id         TEXT PRIMARY KEY,
    call_id    TEXT NOT NULL UNIQUE REFERENCES tool_calls (id),
    args_hash  TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_at TEXT
);

-- Blocked calls the user forwarded to an admin. One per call.
CREATE TABLE IF NOT EXISTS admin_requests (
    id           TEXT PRIMARY KEY,
    call_id      TEXT NOT NULL UNIQUE REFERENCES tool_calls (id),
    args_hash    TEXT NOT NULL,
    user_reason  TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL CHECK (status IN ('WAITING', 'KEPT', 'RELEASED', 'REFUSED', 'EXPIRED')),
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    decided_at   TEXT,
    admin_reason TEXT NOT NULL DEFAULT ''   -- or why it was refused or expired
);

-- No foreign keys: the log must stay readable and verifiable on its own.
CREATE TABLE IF NOT EXISTS audit_log (
    seq          INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL,
    event        TEXT NOT NULL,
    task_id      TEXT,
    call_id      TEXT,
    payload_json TEXT NOT NULL,
    prev_hash    TEXT NOT NULL,
    hash         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
