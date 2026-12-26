import time
from pathlib import Path

from aegis.storage.database import (
    DATABASE_PATH,
    connect,
)


from aegis.storage.settings import ApplicationSettings


SCHEMA_VERSION = 18


def initialize_database(
    path: Path = DATABASE_PATH,
) -> None:

    with connect(path) as connection:

        connection.execute("BEGIN IMMEDIATE")

        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version > SCHEMA_VERSION:
            raise RuntimeError(
                "Unsupported database schema version"
            )

        if version == 0:

            connection.execute("""
                CREATE TABLE IF NOT EXISTS app_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS api_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_api_usage_created_at
                ON api_usage(created_at)
            """)

            connection.execute("""
                INSERT INTO app_metadata (key, value)
                VALUES ('application', 'Aegis AI')
                ON CONFLICT(key) DO NOTHING
            """)

            connection.execute(
                "PRAGMA user_version = 1"
            )


            version = 1

        if version == 1:

            connection.execute("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1
                        CHECK (is_active IN (0, 1))
                )
            """)

            connection.execute("""
                CREATE TABLE auth_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    revoked_at INTEGER,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    CHECK (expires_at > created_at)
                )
            """)

            connection.execute("""
                CREATE INDEX idx_auth_sessions_user
                ON auth_sessions(user_id)
            """)

            connection.execute("""
                CREATE INDEX idx_auth_sessions_expiry
                ON auth_sessions(expires_at)
            """)

            connection.execute("""
                CREATE TABLE login_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    attempted_at INTEGER NOT NULL,
                    successful INTEGER NOT NULL
                        CHECK (successful IN (0, 1))
                )
            """)

            connection.execute("""
                CREATE INDEX idx_login_attempts_time
                ON login_attempts(attempted_at)
            """)

            connection.execute(
                "PRAGMA user_version = 2"
            )

            version = 2

        if version == 2:

            connection.execute("""
                CREATE TABLE application_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    payload TEXT NOT NULL,
                    revision INTEGER NOT NULL
                        CHECK (revision >= 1),
                    updated_at INTEGER NOT NULL
                        CHECK (updated_at >= 0)
                )
            """)

            connection.execute("""
                CREATE TABLE security_audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL CHECK (
                        event_type IN (
                            'settings.updated',
                            'emergency_stop.enabled',
                            'emergency_stop.disabled'
                        )
                    ),
                    settings_revision INTEGER NOT NULL
                        CHECK (settings_revision >= 1),
                    created_at INTEGER NOT NULL
                        CHECK (created_at >= 0)
                )
            """)

            connection.execute("""
                CREATE INDEX idx_security_audit_created_at
                ON security_audit_events(created_at)
            """)

            connection.execute("""
                INSERT INTO application_settings (
                    id,
                    payload,
                    revision,
                    updated_at
                )
                VALUES (1, ?, 1, ?)
            """, (
                ApplicationSettings().model_dump_json(),
                int(time.time()),
            ))

            connection.execute(
                "PRAGMA user_version = 3"
            )

            version = 3

        if version == 3:

            connection.execute("""
                CREATE TABLE conversations (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL
                        CHECK (length(title) BETWEEN 1 AND 120),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_conversations_owner_updated
                ON conversations(user_id, updated_at DESC)
            """)

            connection.execute("""
                CREATE TABLE conversation_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    user_message TEXT NOT NULL
                        CHECK (length(user_message) BETWEEN 1 AND 4000),
                    assistant_message TEXT NOT NULL
                        CHECK (length(assistant_message) BETWEEN 1 AND 20000),
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_conversation_turns_parent
                ON conversation_turns(conversation_id, id)
            """)

            connection.execute(
                "PRAGMA user_version = 4"
            )


            version = 4

        if version == 4:

            connection.execute("""
                CREATE TABLE workspace_records (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    workspace TEXT NOT NULL CHECK (
                        workspace IN (
                            'tasks', 'jobs', 'email',
                            'calendar', 'research', 'coding',
                            'browser', 'memory', 'approvals'
                        )
                    ),
                    payload TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (revision >= 1),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_workspace_records_owner
                ON workspace_records(
                    user_id, workspace, updated_at DESC
                )
            """)

            connection.execute("PRAGMA user_version = 5")


            version = 5

        if version == 5:

            connection.execute("""
                CREATE TABLE workspace_audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    workspace TEXT NOT NULL CHECK (
                        workspace IN (
                            'tasks', 'jobs', 'email',
                            'calendar', 'research', 'coding',
                            'browser', 'memory', 'approvals'
                        )
                    ),
                    record_id TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK (
                        event_type IN (
                            'created', 'updated', 'deleted'
                        )
                    ),
                    revision INTEGER NOT NULL
                        CHECK (revision >= 1),
                    created_at INTEGER NOT NULL
                        CHECK (created_at >= 0),
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_workspace_audit_owner
                ON workspace_audit_events(user_id, id DESC)
            """)

            connection.execute("""
                CREATE TRIGGER workspace_audit_insert
                AFTER INSERT ON workspace_records
                BEGIN
                    INSERT INTO workspace_audit_events (
                        user_id, workspace, record_id,
                        event_type, revision, created_at
                    )
                    VALUES (
                        NEW.user_id, NEW.workspace, NEW.id,
                        'created', NEW.revision,
                        CAST(strftime('%s', 'now') AS INTEGER)
                    );
                END
            """)

            connection.execute("""
                CREATE TRIGGER workspace_audit_update
                AFTER UPDATE ON workspace_records
                BEGIN
                    INSERT INTO workspace_audit_events (
                        user_id, workspace, record_id,
                        event_type, revision, created_at
                    )
                    VALUES (
                        NEW.user_id, NEW.workspace, NEW.id,
                        'updated', NEW.revision,
                        CAST(strftime('%s', 'now') AS INTEGER)
                    );
                END
            """)

            connection.execute("""
                CREATE TRIGGER workspace_audit_delete
                AFTER DELETE ON workspace_records
                BEGIN
                    INSERT INTO workspace_audit_events (
                        user_id, workspace, record_id,
                        event_type, revision, created_at
                    )
                    SELECT
                        OLD.user_id, OLD.workspace, OLD.id,
                        'deleted', OLD.revision,
                        CAST(strftime('%s', 'now') AS INTEGER)
                    WHERE EXISTS (
                        SELECT 1 FROM users
                        WHERE id = OLD.user_id
                    );
                END
            """)

            connection.execute("PRAGMA user_version = 6")

            version = 6

        if version == 6:

            connection.execute("""
                CREATE TABLE career_profiles (
                    user_id INTEGER PRIMARY KEY,
                    payload TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (
                            revision BETWEEN 1
                            AND 9007199254740991
                        ),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE TABLE resume_versions (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL
                        CHECK (length(title) BETWEEN 1 AND 160),
                    media_type TEXT NOT NULL CHECK (
                        media_type IN (
                            'application/pdf',
                            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                            'text/plain'
                        )
                    ),
                    document BLOB NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK (
                        size_bytes BETWEEN 1 AND 10485760
                        AND size_bytes = length(document)
                    ),
                    sha256 TEXT NOT NULL
                        CHECK (length(sha256) = 64),
                    extracted_text TEXT NOT NULL
                        CHECK (length(extracted_text) <= 100000),
                    is_active INTEGER NOT NULL DEFAULT 0
                        CHECK (is_active IN (0, 1)),
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (
                            revision BETWEEN 1
                            AND 9007199254740991
                        ),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_resume_owner_created
                ON resume_versions(user_id, created_at DESC)
            """)

            connection.execute("""
                CREATE UNIQUE INDEX idx_resume_active
                ON resume_versions(user_id)
                WHERE is_active = 1
            """)

            connection.execute("""
                CREATE TABLE career_audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    entity_type TEXT NOT NULL CHECK (
                        entity_type IN ('profile', 'resume')
                    ),
                    entity_id TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK (
                        event_type IN (
                            'created', 'updated',
                            'deleted', 'activated'
                        )
                    ),
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_career_audit_owner
                ON career_audit_events(user_id, id DESC)
            """)

            connection.execute("PRAGMA user_version = 7")

            version = 7

        if version == 7:

            connection.execute("""
                CREATE TABLE job_sources (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    provider TEXT NOT NULL CHECK (
                        provider IN (
                            'greenhouse', 'lever', 'ashby'
                        )
                    ),
                    board TEXT NOT NULL CHECK (
                        length(board) BETWEEN 1 AND 100
                    ),
                    company TEXT NOT NULL CHECK (
                        length(company) BETWEEN 1 AND 160
                    ),
                    enabled INTEGER NOT NULL DEFAULT 1
                        CHECK (enabled IN (0, 1)),
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (
                            revision BETWEEN 1
                            AND 9007199254740991
                        ),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    last_attempt_at INTEGER,
                    last_success_at INTEGER,
                    last_result TEXT NOT NULL DEFAULT 'never'
                        CHECK (
                            last_result IN (
                                'never', 'success',
                                'failed', 'limited'
                            )
                        ),
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    UNIQUE(user_id, provider, board),
                    UNIQUE(user_id, id)
                )
            """)

            connection.execute("""
                CREATE INDEX idx_job_sources_owner
                ON job_sources(user_id, enabled)
            """)

            connection.execute("""
                CREATE TABLE job_listings (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    source_id TEXT NOT NULL,
                    external_id TEXT NOT NULL CHECK (
                        length(external_id) BETWEEN 1 AND 200
                    ),
                    title TEXT NOT NULL CHECK (
                        length(title) BETWEEN 1 AND 160
                    ),
                    location TEXT NOT NULL DEFAULT ''
                        CHECK (length(location) <= 500),
                    department TEXT NOT NULL DEFAULT ''
                        CHECK (length(department) <= 300),
                    description TEXT NOT NULL DEFAULT ''
                        CHECK (length(description) <= 30000),
                    employment_type TEXT NOT NULL DEFAULT ''
                        CHECK (length(employment_type) <= 100),
                    work_mode TEXT NOT NULL DEFAULT 'unknown'
                        CHECK (
                            work_mode IN (
                                'unknown', 'remote',
                                'hybrid', 'onsite'
                            )
                        ),
                    posting_url TEXT NOT NULL CHECK (
                        length(posting_url) BETWEEN 1 AND 2000
                    ),
                    apply_url TEXT NOT NULL DEFAULT ''
                        CHECK (length(apply_url) <= 2000),
                    published_at INTEGER,
                    first_seen_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    is_open INTEGER NOT NULL DEFAULT 1
                        CHECK (is_open IN (0, 1)),
                    FOREIGN KEY (user_id, source_id)
                        REFERENCES job_sources(user_id, id)
                        ON DELETE CASCADE,
                    UNIQUE(user_id, source_id, external_id)
                )
            """)

            connection.execute("""
                CREATE INDEX idx_job_listings_owner_seen
                ON job_listings(
                    user_id, is_open, last_seen_at DESC
                )
            """)

            connection.execute("""
                CREATE TABLE job_application_links (
                    user_id INTEGER NOT NULL,
                    application_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL CHECK (
                        provider IN (
                            'greenhouse', 'lever', 'ashby'
                        )
                    ),
                    board TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (application_id)
                        REFERENCES workspace_records(id)
                        ON DELETE CASCADE,
                    UNIQUE(
                        user_id, provider,
                        board, external_id
                    )
                )
            """)

            connection.execute("""
                CREATE TRIGGER job_application_owner_check
                BEFORE INSERT ON job_application_links
                BEGIN
                    SELECT RAISE(
                        ABORT, 'Invalid job application'
                    )
                    WHERE NOT EXISTS (
                        SELECT 1 FROM workspace_records
                        WHERE id = NEW.application_id
                        AND user_id = NEW.user_id
                        AND workspace = 'jobs'
                    );
                END
            """)

            connection.execute("""
                CREATE TRIGGER job_application_update_check
                BEFORE UPDATE ON job_application_links
                BEGIN
                    SELECT RAISE(
                        ABORT, 'Invalid job application'
                    )
                    WHERE NOT EXISTS (
                        SELECT 1 FROM workspace_records
                        WHERE id = NEW.application_id
                        AND user_id = NEW.user_id
                        AND workspace = 'jobs'
                    );
                END
            """)

            connection.execute("PRAGMA user_version = 8")

            version = 8

        if version == 8:

            connection.execute("""
                CREATE TABLE workflow_runs (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    workflow_type TEXT NOT NULL
                        CHECK (length(workflow_type) BETWEEN 1 AND 100),
                    definition_version INTEGER NOT NULL
                        CHECK (definition_version >= 1),
                    request_key TEXT NOT NULL
                        CHECK (length(request_key) = 36),
                    target_id TEXT NOT NULL
                        CHECK (length(target_id) = 36),
                    status TEXT NOT NULL CHECK (
                        status IN (
                            'queued', 'running',
                            'waiting_approval', 'executing',
                            'completed', 'failed',
                            'cancelled', 'uncertain'
                        )
                    ),
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (
                            revision BETWEEN 1
                            AND 9007199254740991
                        ),
                    cancellation_requested INTEGER
                        NOT NULL DEFAULT 0
                        CHECK (cancellation_requested IN (0, 1)),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    UNIQUE (user_id, id),
                    UNIQUE (user_id, workflow_type, request_key)
                )
            """)

            connection.execute("""
                CREATE INDEX idx_workflow_runs_owner
                ON workflow_runs(
                    user_id, status, updated_at DESC
                )
            """)

            connection.execute("""
                CREATE TABLE workflow_steps (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    run_id TEXT NOT NULL,
                    step_key TEXT NOT NULL
                        CHECK (length(step_key) BETWEEN 1 AND 100),
                    capability TEXT NOT NULL
                        CHECK (length(capability) BETWEEN 1 AND 100),
                    capability_version INTEGER NOT NULL
                        CHECK (capability_version >= 1),
                    status TEXT NOT NULL CHECK (
                        status IN (
                            'queued', 'running',
                            'waiting_approval', 'executing',
                            'completed', 'failed',
                            'cancelled', 'uncertain'
                        )
                    ),
                    input_payload TEXT NOT NULL
                        CHECK (
                            json_valid(input_payload)
                            AND length(CAST(input_payload AS BLOB))
                                <= 32768
                        ),
                    output_payload TEXT
                        CHECK (
                            output_payload IS NULL
                            OR (
                                json_valid(output_payload)
                                AND length(
                                    CAST(output_payload AS BLOB)
                                ) <= 32768
                            )
                        ),
                    attempt_count INTEGER NOT NULL DEFAULT 0
                        CHECK (attempt_count BETWEEN 0 AND 3),
                    available_at INTEGER NOT NULL,
                    lease_token TEXT,
                    lease_expires_at INTEGER,
                    error_code TEXT
                        CHECK (
                            error_code IS NULL
                            OR length(error_code) BETWEEN 1 AND 100
                        ),
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (
                            revision BETWEEN 1
                            AND 9007199254740991
                        ),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    CHECK (
                        (lease_token IS NULL
                            AND lease_expires_at IS NULL)
                        OR
                        (lease_token IS NOT NULL
                            AND lease_expires_at IS NOT NULL)
                    ),
                    FOREIGN KEY (user_id, run_id)
                        REFERENCES workflow_runs(user_id, id)
                        ON DELETE CASCADE,
                    UNIQUE (user_id, run_id, step_key),
                    UNIQUE (user_id, run_id, id)
                )
            """)

            connection.execute("""
                CREATE INDEX idx_workflow_steps_claim
                ON workflow_steps(
                    user_id, status,
                    available_at, lease_expires_at
                )
            """)

            connection.execute("""
                CREATE TABLE workflow_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    run_id TEXT NOT NULL,
                    step_id TEXT,
                    event_type TEXT NOT NULL
                        CHECK (length(event_type) BETWEEN 1 AND 100),
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id, run_id)
                        REFERENCES workflow_runs(user_id, id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (user_id, run_id, step_id)
                        REFERENCES workflow_steps(user_id, run_id, id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_workflow_events_run
                ON workflow_events(user_id, run_id, id)
            """)

            connection.execute("PRAGMA user_version = 9")

            version = 9

        if version == 9:

            # Preserve discovery records and ownership constraints.
            connection.execute("""
                CREATE TABLE job_sources_v10 (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    provider TEXT NOT NULL CHECK (
                        provider IN (
                            'greenhouse', 'lever', 'ashby',
                            'smartrecruiters', 'workable', 'recruitee',
                            'remoteok', 'jobicy', 'wwr', 'manual'
                        )
                    ),
                    board TEXT NOT NULL CHECK (
                        length(board) BETWEEN 1 AND 100
                    ),
                    company TEXT NOT NULL CHECK (
                        length(company) BETWEEN 1 AND 160
                    ),
                    enabled INTEGER NOT NULL DEFAULT 1
                        CHECK (enabled IN (0, 1)),
                    revision INTEGER NOT NULL DEFAULT 1
                        CHECK (
                            revision BETWEEN 1
                            AND 9007199254740991
                        ),
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    last_attempt_at INTEGER,
                    last_success_at INTEGER,
                    last_result TEXT NOT NULL DEFAULT 'never'
                        CHECK (
                            last_result IN (
                                'never', 'success',
                                'failed', 'limited'
                            )
                        ),
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    UNIQUE(user_id, provider, board),
                    UNIQUE(user_id, id)
                )
            """)

            connection.execute("""
                CREATE TABLE job_listings_v10 (
                    employer_name TEXT NOT NULL DEFAULT ''
                        CHECK (length(employer_name) <= 160),
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    source_id TEXT NOT NULL,
                    external_id TEXT NOT NULL CHECK (
                        length(external_id) BETWEEN 1 AND 200
                    ),
                    title TEXT NOT NULL CHECK (
                        length(title) BETWEEN 1 AND 160
                    ),
                    location TEXT NOT NULL DEFAULT ''
                        CHECK (length(location) <= 500),
                    department TEXT NOT NULL DEFAULT ''
                        CHECK (length(department) <= 300),
                    description TEXT NOT NULL DEFAULT ''
                        CHECK (length(description) <= 30000),
                    employment_type TEXT NOT NULL DEFAULT ''
                        CHECK (length(employment_type) <= 100),
                    work_mode TEXT NOT NULL DEFAULT 'unknown'
                        CHECK (
                            work_mode IN (
                                'unknown', 'remote',
                                'hybrid', 'onsite'
                            )
                        ),
                    posting_url TEXT NOT NULL CHECK (
                        length(posting_url) BETWEEN 1 AND 2000
                    ),
                    apply_url TEXT NOT NULL DEFAULT ''
                        CHECK (length(apply_url) <= 2000),
                    published_at INTEGER,
                    first_seen_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    is_open INTEGER NOT NULL DEFAULT 1
                        CHECK (is_open IN (0, 1)),
                    FOREIGN KEY (user_id, source_id)
                        REFERENCES job_sources_v10(user_id, id)
                        ON DELETE CASCADE,
                    UNIQUE(user_id, source_id, external_id)
                )
            """)

            connection.execute("""
                CREATE TABLE job_application_links_v10 (
                    user_id INTEGER NOT NULL,
                    application_id TEXT NOT NULL,
                    provider TEXT NOT NULL CHECK (
                        provider IN (
                            'greenhouse', 'lever', 'ashby',
                            'smartrecruiters', 'workable', 'recruitee',
                            'remoteok', 'jobicy', 'wwr', 'manual'
                        )
                    ),
                    board TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    posting_url TEXT NOT NULL DEFAULT ''
                        CHECK (length(posting_url) <= 2000),
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (application_id)
                        REFERENCES workspace_records(id)
                        ON DELETE CASCADE,
                    UNIQUE(
                        user_id, provider,
                        board, external_id
                    )
                )
            """)

            connection.execute("""
                INSERT INTO job_sources_v10 (id, user_id, provider, board, company, enabled, revision, created_at, updated_at, last_attempt_at, last_success_at, last_result)
                SELECT id, user_id, provider, board, company, enabled, revision, created_at, updated_at, last_attempt_at, last_success_at, last_result FROM job_sources
            """)

            old_count = connection.execute(
                "SELECT COUNT(*) FROM job_sources"
            ).fetchone()[0]

            new_count = connection.execute(
                "SELECT COUNT(*) FROM job_sources_v10"
            ).fetchone()[0]

            if old_count != new_count:
                raise RuntimeError("Discovery migration mismatch")

            mismatch = connection.execute(
                "SELECT id, user_id, provider, board, company, enabled, revision, created_at, updated_at, last_attempt_at, last_success_at, last_result FROM job_sources "
                "EXCEPT SELECT id, user_id, provider, board, company, enabled, revision, created_at, updated_at, last_attempt_at, last_success_at, last_result FROM job_sources_v10"
            ).fetchone()

            if mismatch is not None:
                raise RuntimeError("Discovery records changed")

            connection.execute("""
                INSERT INTO job_listings_v10 (id, user_id, source_id, external_id, title, location, department, description, employment_type, work_mode, posting_url, apply_url, published_at, first_seen_at, last_seen_at, is_open)
                SELECT id, user_id, source_id, external_id, title, location, department, description, employment_type, work_mode, posting_url, apply_url, published_at, first_seen_at, last_seen_at, is_open FROM job_listings
            """)

            old_count = connection.execute(
                "SELECT COUNT(*) FROM job_listings"
            ).fetchone()[0]

            new_count = connection.execute(
                "SELECT COUNT(*) FROM job_listings_v10"
            ).fetchone()[0]

            if old_count != new_count:
                raise RuntimeError("Discovery migration mismatch")

            mismatch = connection.execute(
                "SELECT id, user_id, source_id, external_id, title, location, department, description, employment_type, work_mode, posting_url, apply_url, published_at, first_seen_at, last_seen_at, is_open FROM job_listings "
                "EXCEPT SELECT id, user_id, source_id, external_id, title, location, department, description, employment_type, work_mode, posting_url, apply_url, published_at, first_seen_at, last_seen_at, is_open FROM job_listings_v10"
            ).fetchone()

            if mismatch is not None:
                raise RuntimeError("Discovery records changed")

            connection.execute("""
                INSERT INTO job_application_links_v10 (user_id, application_id, provider, board, external_id, created_at)
                SELECT user_id, application_id, provider, board, external_id, created_at FROM job_application_links
            """)

            old_count = connection.execute(
                "SELECT COUNT(*) FROM job_application_links"
            ).fetchone()[0]

            new_count = connection.execute(
                "SELECT COUNT(*) FROM job_application_links_v10"
            ).fetchone()[0]

            if old_count != new_count:
                raise RuntimeError("Discovery migration mismatch")

            mismatch = connection.execute(
                "SELECT user_id, application_id, provider, board, external_id, created_at FROM job_application_links "
                "EXCEPT SELECT user_id, application_id, provider, board, external_id, created_at FROM job_application_links_v10"
            ).fetchone()

            if mismatch is not None:
                raise RuntimeError("Discovery records changed")

            connection.execute("DROP TABLE job_listings")
            connection.execute("DROP TABLE job_application_links")
            connection.execute("DROP TABLE job_sources")

            connection.execute(
                "ALTER TABLE job_sources_v10 RENAME TO job_sources"
            )

            connection.execute(
                "ALTER TABLE job_listings_v10 RENAME TO job_listings"
            )

            connection.execute(
                "ALTER TABLE job_application_links_v10 RENAME TO job_application_links"
            )

            connection.execute("""
                CREATE INDEX idx_job_sources_owner
                ON job_sources(user_id, enabled)
            """)

            connection.execute("""
                CREATE INDEX idx_job_listings_owner_seen
                ON job_listings(
                    user_id, is_open, last_seen_at DESC
                )
            """)

            connection.execute("""
                CREATE TRIGGER job_application_owner_check
                BEFORE INSERT ON job_application_links
                BEGIN
                    SELECT RAISE(
                        ABORT, 'Invalid job application'
                    )
                    WHERE NOT EXISTS (
                        SELECT 1 FROM workspace_records
                        WHERE id = NEW.application_id
                        AND user_id = NEW.user_id
                        AND workspace = 'jobs'
                    );
                END
            """)

            connection.execute("""
                CREATE TRIGGER job_application_update_check
                BEFORE UPDATE ON job_application_links
                BEGIN
                    SELECT RAISE(
                        ABORT, 'Invalid job application'
                    )
                    WHERE NOT EXISTS (
                        SELECT 1 FROM workspace_records
                        WHERE id = NEW.application_id
                        AND user_id = NEW.user_id
                        AND workspace = 'jobs'
                    );
                END
            """)

            connection.execute("""
                CREATE INDEX idx_job_application_links_application
                ON job_application_links(user_id, application_id)
            """)

            connection.execute("""
                CREATE INDEX idx_job_listings_owner_url
                ON job_listings(user_id, posting_url)
            """)

            if connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchone() is not None:
                raise RuntimeError("Discovery foreign key failure")

            connection.execute("""
                CREATE TABLE discovery_provider_throttle (
                    provider TEXT PRIMARY KEY
                        CHECK (provider IN ('jobicy', 'remoteok', 'wwr')),
                    last_attempt_at INTEGER NOT NULL
                        CHECK (last_attempt_at >= 0)
                )
            """)

            connection.execute("""
                CREATE TABLE job_import_references (
                    user_id INTEGER NOT NULL,
                    provider TEXT NOT NULL CHECK (
                        provider IN (
                            'greenhouse', 'lever', 'ashby',
                            'smartrecruiters', 'jobicy',
                            'remoteok', 'wwr', 'manual'
                        )
                    ),
                    board TEXT NOT NULL CHECK (
                        length(board) BETWEEN 1 AND 100
                    ),
                    external_id TEXT NOT NULL CHECK (
                        length(external_id) BETWEEN 1 AND 200
                    ),
                    original_url TEXT NOT NULL CHECK (
                        length(original_url) BETWEEN 1 AND 2000
                    ),
                    created_at INTEGER NOT NULL
                        CHECK (created_at >= 0),
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    PRIMARY KEY (
                        user_id, provider, board,
                        external_id, original_url
                    )
                )
            """)

            connection.execute("""
                CREATE INDEX idx_job_import_references_url
                ON job_import_references(
                    user_id, original_url
                )
            """)

            connection.execute("""
                CREATE TABLE application_documents (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    application_id TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK (
                        kind IN (
                            'tailored_resume',
                            'cover_letter',
                            'application_package'
                        )
                    ),
                    version INTEGER NOT NULL
                        CHECK (version BETWEEN 1 AND 20),
                    title TEXT NOT NULL CHECK (
                        length(title) BETWEEN 1 AND 160
                    ),
                    content TEXT NOT NULL CHECK (
                        length(content) BETWEEN 1 AND 100000
                    ),
                    size_bytes INTEGER NOT NULL CHECK (
                        size_bytes BETWEEN 1 AND 400000
                        AND size_bytes =
                            length(CAST(content AS BLOB))
                    ),
                    sha256 TEXT NOT NULL
                        CHECK (length(sha256) = 64),
                    source_resume_id TEXT NOT NULL,
                    source_resume_revision INTEGER NOT NULL
                        CHECK (source_resume_revision >= 1),
                    source_resume_sha256 TEXT NOT NULL
                        CHECK (length(source_resume_sha256) = 64),
                    profile_revision INTEGER NOT NULL
                        CHECK (profile_revision >= 0),
                    application_revision INTEGER NOT NULL
                        CHECK (application_revision >= 1),
                    generation_version TEXT NOT NULL CHECK (
                        length(generation_version)
                            BETWEEN 1 AND 80
                    ),
                    created_at INTEGER NOT NULL
                        CHECK (created_at >= 0),
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (application_id)
                        REFERENCES workspace_records(id)
                        ON DELETE CASCADE,
                    UNIQUE (
                        user_id, application_id, kind, version
                    )
                )
            """)

            connection.execute("""
                CREATE TRIGGER application_documents_owner_check
                BEFORE INSERT ON application_documents
                BEGIN
                    SELECT RAISE(
                        ABORT, 'Invalid application document'
                    )
                    WHERE NOT EXISTS (
                        SELECT 1 FROM workspace_records
                        WHERE id = NEW.application_id
                        AND user_id = NEW.user_id
                        AND workspace = 'jobs'
                        AND revision = NEW.application_revision
                    );

                    SELECT RAISE(
                        ABORT, 'Invalid source resume'
                    )
                    WHERE NOT EXISTS (
                        SELECT 1 FROM resume_versions
                        WHERE id = NEW.source_resume_id
                        AND user_id = NEW.user_id
                        AND revision = NEW.source_resume_revision
                        AND sha256 = NEW.source_resume_sha256
                    );
                END
            """)

            connection.execute("""
                CREATE TRIGGER application_documents_immutable
                BEFORE UPDATE ON application_documents
                BEGIN
                    SELECT RAISE(
                        ABORT, 'Document version is immutable'
                    );
                END
            """)

            connection.execute("PRAGMA user_version = 10")

            version = 10

        if version == 10:

            connection.execute("""
                CREATE TABLE IF NOT EXISTS recommendation_snapshots (
                    user_id INTEGER PRIMARY KEY,
                    payload TEXT NOT NULL CHECK (
                        length(CAST(payload AS BLOB))
                        BETWEEN 2 AND 262144
                    ),
                    revision INTEGER NOT NULL CHECK (
                        revision >= 1
                    ),
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute(
                "PRAGMA user_version = 11"
            )

            version = 11

        if version == 11:
            connection.execute("""
                ALTER TABLE job_sources ADD COLUMN import_only INTEGER
                NOT NULL DEFAULT 0 CHECK (import_only IN (0, 1))
            """)
            connection.execute("PRAGMA user_version = 12")

            version = 12

        if version == 12:
            from aegis.storage.submission_schema import (
                install_schema,
            )

            install_schema(connection)

            connection.execute("PRAGMA user_version = 13")
            version = 13

        if version == 13:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS job_intelligence (
                    listing_id TEXT PRIMARY KEY REFERENCES job_listings(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    listing_hash TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    model TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL CHECK(length(CAST(payload AS BLOB)) <= 131072),
                    created_at INTEGER NOT NULL
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_job_intelligence_content
                    ON job_intelligence(user_id, content_hash, model, status)
            """)
            connection.execute("PRAGMA user_version = 14")

            version = 14

        if version == 14:
            connection.execute("""
                CREATE TABLE candidate_ai_grants (
                    token_hash TEXT PRIMARY KEY CHECK(length(token_hash)=64),
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    session_id INTEGER NOT NULL,
                    purpose TEXT NOT NULL CHECK(purpose='candidate_match_v1'),
                    digest TEXT NOT NULL CHECK(length(digest)=64),
                    resume_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
                    claimed_at INTEGER,
                    status TEXT NOT NULL CHECK(status IN ('previewed','claimed','completed','failed')),
                    input_tokens INTEGER CHECK(input_tokens>=0),
                    output_tokens INTEGER CHECK(output_tokens>=0),
                    total_tokens INTEGER CHECK(total_tokens>=0)
                )
            """)
            connection.execute("CREATE INDEX idx_candidate_ai_created ON candidate_ai_grants(user_id, created_at)")
            connection.execute("PRAGMA user_version = 15")
            version = 15

        if version == 15:
            connection.execute("""
                CREATE TABLE scheduled_execution_grants (
                    user_id INTEGER NOT NULL
                        CHECK (user_id = 1),
                    run_id TEXT NOT NULL,
                    capability TEXT NOT NULL
                        CHECK (capability = 'memory.context'),
                    capability_version INTEGER NOT NULL
                        CHECK (capability_version = 1),
                    input_digest TEXT NOT NULL
                        CHECK (length(input_digest) = 64),
                    settings_revision INTEGER NOT NULL
                        CHECK (settings_revision >= 1),
                    scheduled_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked_at INTEGER,
                    CHECK (scheduled_at > created_at),
                    CHECK (expires_at > scheduled_at),
                    CHECK (expires_at <= scheduled_at + 86400),
                    PRIMARY KEY (user_id, run_id),
                    FOREIGN KEY (user_id, run_id)
                        REFERENCES workflow_runs(user_id, id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE INDEX idx_scheduled_grants_due
                ON scheduled_execution_grants(
                    user_id,
                    scheduled_at,
                    expires_at
                )
            """)

            connection.execute("PRAGMA user_version = 16")

        if version <= 16:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS owner_notes (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    original TEXT NOT NULL,
                    body TEXT NOT NULL,
                    category TEXT NOT NULL,
                    created TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    event_id TEXT UNIQUE REFERENCES workspace_records(id) ON DELETE SET NULL,
                    revision INTEGER NOT NULL DEFAULT 1
                )
            """)
            connection.execute("PRAGMA user_version = 17")

        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version == 17:
            from aegis.storage.notes_schema import install_schema

            install_schema(connection)

            connection.execute("PRAGMA user_version = 18")
