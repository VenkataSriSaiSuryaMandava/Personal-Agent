"""Database schema for persistent submission grants."""


def install_schema(connection):
    connection.execute("""
        CREATE TABLE submission_approvals (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            application_id TEXT NOT NULL,
            document_id TEXT NOT NULL,
            document_sha256 TEXT NOT NULL
                CHECK(length(document_sha256) = 64),
            application_revision INTEGER NOT NULL,
            application_sha256 TEXT NOT NULL
                CHECK(length(application_sha256) = 64),
            adapter TEXT NOT NULL,
            destination TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            claimed_at INTEGER,
            state TEXT NOT NULL
                CHECK(state IN (
                    'approved',
                    'claimed',
                    'confirmed',
                    'uncertain',
                    'revoked'
                )),
            FOREIGN KEY(user_id)
                REFERENCES users(id),
            FOREIGN KEY(application_id)
                REFERENCES workspace_records(id),
            FOREIGN KEY(document_id)
                REFERENCES application_documents(id),
            CHECK(expires_at > created_at)
        )
    """)

    connection.execute("""
        CREATE UNIQUE INDEX submission_single_attempt
        ON submission_approvals(user_id, application_id)
        WHERE state IN (
            'claimed', 'confirmed', 'uncertain'
        )
    """)

    connection.execute("""
        CREATE INDEX submission_daily_lookup
        ON submission_approvals(user_id, claimed_at)
    """)

    connection.execute("""
        CREATE TRIGGER submission_claim_history_protection
        BEFORE DELETE ON submission_approvals
        WHEN OLD.state IN (
            'claimed', 'confirmed', 'uncertain'
        )
        BEGIN
            SELECT RAISE(
                ABORT,
                'Submission history must be preserved'
            );
        END
    """)

    connection.execute("""
        CREATE TRIGGER submission_state_transition
        BEFORE UPDATE OF state ON submission_approvals
        WHEN NOT (
            OLD.state = NEW.state
            OR (
                OLD.state = 'approved'
                AND NEW.state IN ('claimed', 'revoked')
            )
            OR (
                OLD.state = 'claimed'
                AND NEW.state IN ('confirmed', 'uncertain')
            )
            OR (
                OLD.state = 'uncertain'
                AND NEW.state = 'confirmed'
            )
        )
        BEGIN
            SELECT RAISE(
                ABORT,
                'Invalid submission state transition'
            );
        END
    """)
