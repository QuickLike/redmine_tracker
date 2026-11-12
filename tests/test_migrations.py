"""Тесты применения миграций локальной базы данных."""

from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from classes import Activity, ActivityType, ClockifyActivity
from db.db import Database
from migrations.a7f3c9e1_redmine_clockify_relation import (
    upgrade as upgrade_redmine_clockify_relation,
)
from migrations.b4f2c8d1_clockify_activity_transfer import (
    upgrade as upgrade_clockify_activity_transfer,
)


class MigrationTestCase(TestCase):
    """Проверяет миграцию связи Redmine с активностями Clockify."""

    def test_migration_creates_one_to_many_relation_and_runs_once(self):
        """Миграция переносит связь и не выполняется повторно."""
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "tracker.db"
            db = Database(str(db_path))
            db.initialize("config/RedmineTracker.sql")

            db.run_migrations("migrations")
            db.run_migrations("migrations")

            activity_columns = {
                row[1]
                for row in db.cursor.execute("PRAGMA table_info(activity)").fetchall()
            }
            time_entry_columns = {
                row[1]
                for row in db.cursor.execute("PRAGMA table_info(time_entry)").fetchall()
            }
            migration = db.cursor.execute(
                "SELECT name, executed_at FROM migration"
            ).fetchall()
            clockify_activity_columns = {
                row[1]
                for row in db.cursor.execute(
                    "PRAGMA table_info(clockify_activity)"
                ).fetchall()
            }
            activity_foreign_keys = {
                row[3]: row[2]
                for row in db.cursor.execute(
                    "PRAGMA foreign_key_list(activity)"
                ).fetchall()
            }

            self.assertIn("time_entry_id", activity_columns)
            self.assertIn("activity_type_id", activity_columns)
            self.assertNotIn("vetro_project_id", activity_columns)
            self.assertNotIn("activity_id", time_entry_columns)
            self.assertEqual(
                clockify_activity_columns,
                {"id", "project_id", "activity_type_id", "title", "is_active"},
            )
            self.assertEqual(activity_foreign_keys["time_entry_id"], "time_entry")
            self.assertEqual(
                [row[0] for row in migration],
                [
                    "a7f3c9e1_redmine_clockify_relation.py",
                    "b4f2c8d1_clockify_activity_transfer.py",
                    "c8d4e2f1_clockify_activities.py",
                ],
            )
            self.assertTrue(all(row[1] for row in migration))
            db.con.close()

    def test_transfer_history_preserves_date_from_redmine_entry(self):
        """Повторный ID Clockify не переносит признак отправки на другую дату."""
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "tracker.db"
            db = Database(str(db_path))
            db.initialize("config/RedmineTracker.sql")
            upgrade_redmine_clockify_relation(db.con)
            db.cursor.execute("PRAGMA foreign_keys = OFF")
            db.cursor.execute(
                """INSERT INTO time_entry(
                       id, description, date, time_spent,
                       task_id, activity_type_id, author_id
                   ) VALUES(42, 'Работа', '2026-09-04', 1.333, 64774, 9, 1)"""
            )
            db.cursor.execute(
                """INSERT INTO activity(
                       id, description, author_id, time_spent, date_start,
                       date_end, tag_id, task_id, time_entry_id
                   ) VALUES(
                       'clockify-id', 'Работа', 1, 2.167,
                       '2026-09-07 11:40:00', '2026-09-07 13:50:00',
                       'tag', 64774, 42
                   )"""
            )
            upgrade_clockify_activity_transfer(db.con)

            self.assertTrue(
                db.has_time_entry(
                    "clockify-id",
                    date(2026, 9, 4),
                )
            )
            self.assertFalse(
                db.has_time_entry(
                    "clockify-id",
                    date(2026, 9, 7),
                )
            )
            db.con.close()

    def test_new_transfer_is_saved_for_activity_date(self):
        """Успешный перенос сохраняется для даты исходной активности."""
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "tracker.db"
            db = Database(str(db_path))
            db.initialize("config/RedmineTracker.sql")
            db.run_migrations("migrations")
            db.cursor.execute("PRAGMA foreign_keys = OFF")
            activity = Activity(
                id="clockify-id",
                author_id=1,
                activity_type_id=57,
                task_id=64774,
                tag_id="tag",
                description="Работа",
                project_id="project",
                time_spent=2.167,
                date_start=datetime(2026, 9, 7, 11, 40),
                date_end=datetime(2026, 9, 7, 13, 50),
            )
            db.insert_activities([activity])

            db.insert_time_entry(activity, [activity], 42)

            activity_type_id = db.cursor.execute(
                "SELECT activity_type_id FROM time_entry WHERE id = 42 LIMIT 1"
            ).fetchone()[0]

            self.assertEqual(activity_type_id, 57)
            self.assertTrue(
                db.has_time_entry(
                    "clockify-id",
                    date(2026, 9, 7),
                )
            )
            self.assertFalse(
                db.has_time_entry(
                    "clockify-id",
                    date(2026, 9, 4),
                )
            )
            db.con.close()

    def test_multiple_activities_can_reference_one_time_entry(self):
        """Несколько активностей Clockify могут ссылаться на одну запись Redmine."""
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "tracker.db"
            db = Database(str(db_path))
            db.initialize("config/RedmineTracker.sql")
            db.run_migrations("migrations")
            db.cursor.execute("PRAGMA foreign_keys = OFF")
            db.cursor.execute(
                """INSERT INTO time_entry(
                       id, description, date, time_spent,
                       task_id, activity_type_id, author_id
                   ) VALUES(42, 'Работа', '2026-07-14', 1, 51906, 9, 1)"""
            )
            for activity_id in ("first", "second"):
                db.cursor.execute(
                    """INSERT INTO activity(
                           id, description, author_id, time_spent, date_start,
                           tag_id, time_entry_id
                       ) VALUES(?, 'Работа', 1, 0.5, '2026-07-14', 'tag', 42)""",
                    (activity_id,),
                )

            count = db.cursor.execute(
                "SELECT COUNT(*) FROM activity WHERE time_entry_id = 42"
            ).fetchone()[0]

            self.assertEqual(count, 2)
            db.con.close()

    def test_activity_type_relations_are_saved_and_resolved(self):
        """База находит деятельность по проекту и Task Clockify."""

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "tracker.db"
            db = Database(str(db_path))
            db.initialize("config/RedmineTracker.sql")
            db.run_migrations("migrations")
            db.sync_activity_types(
                [
                    ActivityType(id=9, title="Разработка"),
                    ActivityType(id=57, title="Code review"),
                ]
            )
            db.insert_clockify_activities(
                [
                    ClockifyActivity(
                        id="review",
                        project_id="vetro",
                        title="Code review",
                        activity_type_id=57,
                    )
                ]
            )

            self.assertEqual(db.get_default_activity_type_id(), 9)
            self.assertEqual(db.get_activity_type_id("vetro", "review"), 57)
            self.assertIsNone(db.get_activity_type_id("ml", "review"))
            db.con.close()
