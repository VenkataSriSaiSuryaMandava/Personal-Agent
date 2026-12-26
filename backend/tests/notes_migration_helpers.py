def remove_schema_18(connection):
    """Reconstruct historical schemas in isolated tests."""
    connection.execute(
        "DROP TRIGGER IF EXISTS note_version_before_update"
    )

    for table in (
        "note_message_links",
        "note_relationships",
        "note_tags",
        "note_category_links",
        "note_versions",
        "note_messages",
        "note_conversations",
        "note_categories",
    ):
        connection.execute(f"DROP TABLE IF EXISTS {table}")

    connection.execute(
        "DROP INDEX IF EXISTS idx_owner_notes_identity"
    )
