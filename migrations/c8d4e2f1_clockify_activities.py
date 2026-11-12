"""Связывает Tasks Clockify с деятельностями Redmine."""

import sqlite3


def upgrade(connection: sqlite3.Connection):
    """Создаёт справочник деятельностей Clockify и обновляет трудозатраты."""

    connection.execute(
        "ALTER TABLE activity RENAME COLUMN vetro_project_id TO activity_type_id"
    )
    connection.execute(
        """UPDATE activity
           SET activity_type_id = (
               SELECT time_entry.activity_type_id
               FROM time_entry
               WHERE time_entry.id = activity.time_entry_id
               LIMIT 1
           )"""
    )
    connection.execute(
        "ALTER TABLE activity_type ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT true"
    )
    connection.execute("DROP TABLE vetro_project")
    connection.execute(
        """CREATE TABLE clockify_activity (
               id VARCHAR PRIMARY KEY,
               project_id VARCHAR NOT NULL,
               activity_type_id INTEGER NOT NULL,
               title VARCHAR NOT NULL,
               is_active BOOLEAN NOT NULL DEFAULT true,
               UNIQUE(project_id, activity_type_id),
               FOREIGN KEY (activity_type_id) REFERENCES activity_type(id)
           )"""
    )
    connection.execute(
        """CREATE INDEX clockify_activity_project_id_idx
           ON clockify_activity(project_id)"""
    )
