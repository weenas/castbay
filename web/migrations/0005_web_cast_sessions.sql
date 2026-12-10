-- Web cast session telemetry written by cast.weenas.com signaling Worker.
CREATE TABLE IF NOT EXISTS web_cast_sessions (
    session_id TEXT PRIMARY KEY,
    generation INTEGER NOT NULL DEFAULT 1,
    account_sub TEXT,
    joined_at TEXT NOT NULL,
    approved_at TEXT,
    offer_at TEXT,
    answer_at TEXT,
    connected_at TEXT,
    last_heartbeat_at TEXT,
    ended_at TEXT,
    needs_approval INTEGER NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL DEFAULT 'in_progress',
    failure_stage TEXT,
    failure_reason TEXT,
    truncated INTEGER NOT NULL DEFAULT 0,
    recovery_count INTEGER NOT NULL DEFAULT 0,
    browser_family TEXT,
    source_kind TEXT,
    route_kind TEXT,
    duration_ms INTEGER
);

CREATE INDEX IF NOT EXISTS idx_web_cast_sessions_joined_at ON web_cast_sessions(joined_at);
CREATE INDEX IF NOT EXISTS idx_web_cast_sessions_outcome ON web_cast_sessions(outcome);
