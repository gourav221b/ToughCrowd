"""Tables for a run. The same statements work in Postgres and SQLite.

Times are milliseconds since 1970, so both databases and the browser agree.
`{json}` becomes JSONB in Postgres and TEXT in SQLite.
"""

RUN_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS runs (
      id TEXT PRIMARY KEY,
      workspace TEXT NOT NULL,
      title TEXT NOT NULL,
      mode TEXT NOT NULL,
      agent {json} NOT NULL,
      pack {json} NOT NULL,
      options {json} NOT NULL,
      status TEXT NOT NULL,
      reason TEXT,
      token_limit BIGINT NOT NULL,
      tokens_reserved BIGINT NOT NULL DEFAULT 0,
      tokens_used BIGINT NOT NULL DEFAULT 0,
      last_seq BIGINT NOT NULL DEFAULT 0,
      created_at BIGINT NOT NULL,
      finished_at BIGINT,
      idempotency_key TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversations (
      id TEXT PRIMARY KEY,
      run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
      position INTEGER NOT NULL,
      scenario_id TEXT NOT NULL,
      title TEXT NOT NULL,
      persona TEXT NOT NULL,
      variables {json} NOT NULL,
      status TEXT NOT NULL,
      reason TEXT,
      turns_taken INTEGER NOT NULL DEFAULT 0,
      customer_state {json} NOT NULL,
      pending_text TEXT,
      sent_at BIGINT,
      failures INTEGER NOT NULL DEFAULT 0,
      next_at BIGINT NOT NULL DEFAULT 0,
      dispatched_until BIGINT NOT NULL DEFAULT 0,
      lease_until BIGINT NOT NULL DEFAULT 0,
      lease_token TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS turns (
      conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
      number INTEGER NOT NULL,
      customer TEXT NOT NULL,
      agent TEXT NOT NULL,
      tool_calls {json},
      latency_ms INTEGER NOT NULL,
      PRIMARY KEY (conversation_id, number)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS checks (
      conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
      rule_id TEXT NOT NULL,
      title TEXT NOT NULL,
      severity TEXT NOT NULL,
      outcome TEXT NOT NULL,
      explanation TEXT NOT NULL,
      turn INTEGER,
      quote TEXT,
      decided_by TEXT NOT NULL,
      PRIMARY KEY (conversation_id, rule_id)
    )
    """,
    # The outbox and the replay log are the same table: an event is written with
    # the change it describes, then published, and stays for late readers.
    """
    CREATE TABLE IF NOT EXISTS events (
      run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
      seq BIGINT NOT NULL,
      type TEXT NOT NULL,
      conversation_id TEXT,
      turn INTEGER,
      published INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY (run_id, seq)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS usage_entries (
      run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
      conversation_id TEXT NOT NULL,
      purpose TEXT NOT NULL,
      model TEXT NOT NULL,
      tokens_in INTEGER NOT NULL,
      tokens_out INTEGER NOT NULL,
      at BIGINT NOT NULL
    )
    """,
]

# A Durable Object holds one run, so it can skip these and save row writes.
INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS runs_once ON runs (workspace, idempotency_key)",
    "CREATE INDEX IF NOT EXISTS runs_recent ON runs (workspace, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS conversations_of_run ON conversations (run_id, position)",
    "CREATE INDEX IF NOT EXISTS conversations_due ON conversations (next_at) "
    "WHERE status IN ('queued', 'running', 'waiting', 'judging')",
    "CREATE INDEX IF NOT EXISTS events_to_publish ON events (run_id, seq) WHERE published = 0",
    "CREATE INDEX IF NOT EXISTS usage_of_run ON usage_entries (run_id)",
]


def statements(dialect: str, *, indexes: bool = True) -> list[str]:
    json_type = "JSONB" if dialect == "postgres" else "TEXT"
    tables = [sql.replace("{json}", json_type) for sql in RUN_TABLES]
    if dialect == "sqlite":
        # Keep rows inside the primary key's own tree, so an insert writes one row
        # and not two. Cloudflare's free plan counts every row written.
        tables = [
            sql.rstrip() + " WITHOUT ROWID" if "PRIMARY KEY" in sql else sql for sql in tables
        ]
    return tables + (INDEXES if indexes else [])
