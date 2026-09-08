"""Сохраняет историю переносов активностей Clockify по датам."""

import sqlite3


def upgrade(connection: sqlite3.Connection):
    """Создаёт историю переносов и заполняет её существующими связями."""

    connection.execute(
        """CREATE TABLE activity_transfer (
               activity_id VARCHAR NOT NULL,
               activity_date DATE NOT NULL,
               time_entry_id INTEGER NOT NULL,
               PRIMARY KEY (activity_id, activity_date),
               FOREIGN KEY (time_entry_id) REFERENCES time_entry(id)
           )"""
    )
    connection.execute(
        """INSERT INTO activity_transfer(activity_id, activity_date, time_entry_id)
           SELECT activity.id, DATE(time_entry.date), activity.time_entry_id
           FROM activity
           JOIN time_entry ON time_entry.id = activity.time_entry_id"""
    )
