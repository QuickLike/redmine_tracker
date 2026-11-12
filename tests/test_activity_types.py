"""Тесты сопоставления деятельностей Redmine и Clockify."""

from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

from classes import ActivityType, ClockifyActivity, ClockifyProject, Tag
from services.activity_types import ActivityTypeSyncService


class ActivityTypeSyncServiceTestCase(TestCase):
    """Проверяет синхронизацию деятельностей во всех проектах Clockify."""

    def test_first_sync_creates_missing_activities_in_every_project(self):
        """Первый запуск создаёт справочник и отключает прежние Tasks."""

        clock = Mock()
        clock.get_projects.return_value = [
            ClockifyProject(id="vetro", title="Ветро"),
            ClockifyProject(id="ml", title="Машинное обучение"),
        ]
        clock.get_project_activities.side_effect = [
            [
                ClockifyActivity(
                    id="development",
                    project_id="vetro",
                    title="Разработка",
                ),
                ClockifyActivity(
                    id="legacy",
                    project_id="vetro",
                    title="Telegram Bot",
                ),
            ],
            [],
        ]
        created_ids = iter(("vetro-review", "ml-development", "ml-review"))
        clock.create_project_activity.side_effect = lambda project_id, title: (
            ClockifyActivity(
                id=next(created_ids),
                project_id=project_id,
                title=title,
            )
        )
        db = Mock()
        db.get_clockify_activities.return_value = []

        ActivityTypeSyncService(clock, db).sync(
            [
                ActivityType(id=9, title="Разработка"),
                ActivityType(id=57, title="Code review"),
            ]
        )

        self.assertEqual(clock.create_project_activity.call_count, 3)
        clock.update_project_activity.assert_called_once_with(
            ClockifyActivity(
                id="legacy",
                project_id="vetro",
                title="Telegram Bot",
            ),
            "Telegram Bot",
            False,
        )
        self.assertEqual(db.insert_clockify_activities.call_count, 2)

    def test_repeated_sync_does_not_change_matching_activities(self):
        """Повторный запуск не создаёт и не обновляет совпадающие Tasks."""

        relation = ClockifyActivity(
            id="development",
            project_id="vetro",
            title="Разработка",
            activity_type_id=9,
        )
        clock = Mock()
        clock.get_projects.return_value = [
            ClockifyProject(id="vetro", title="Ветро")
        ]
        clock.get_project_activities.return_value = [
            ClockifyActivity(
                id="development",
                project_id="vetro",
                title="Разработка",
            )
        ]
        db = Mock()
        db.get_clockify_activities.return_value = [relation]

        ActivityTypeSyncService(clock, db).sync(
            [ActivityType(id=9, title="Разработка")]
        )

        clock.create_project_activity.assert_not_called()
        clock.update_project_activity.assert_not_called()

    def test_sync_renames_current_and_disables_removed_activity(self):
        """Название обновляется, а удалённая в Redmine деятельность завершается."""

        development = ClockifyActivity(
            id="development",
            project_id="vetro",
            title="Development",
            activity_type_id=9,
        )
        review = ClockifyActivity(
            id="review",
            project_id="vetro",
            title="Code review",
            activity_type_id=57,
        )
        clock = Mock()
        clock.get_projects.return_value = [
            ClockifyProject(id="vetro", title="Ветро")
        ]
        clock.get_project_activities.return_value = [development, review]
        clock.update_project_activity.side_effect = lambda activity, title, active: (
            ClockifyActivity(
                id=activity.id,
                project_id=activity.project_id,
                title=title,
                activity_type_id=activity.activity_type_id,
                is_active=active,
            )
        )
        db = Mock()
        db.get_clockify_activities.return_value = [development, review]

        ActivityTypeSyncService(clock, db).sync(
            [ActivityType(id=9, title="Разработка")]
        )

        self.assertEqual(clock.update_project_activity.call_count, 2)
        clock.update_project_activity.assert_any_call(
            development,
            "Разработка",
            True,
        )
        clock.update_project_activity.assert_any_call(
            review,
            "Code review",
            False,
        )


class ClockifyActivityParsingTestCase(TestCase):
    """Проверяет преобразование выбранного Task в деятельность Redmine."""

    @patch("api.clockify.requests.get")
    def test_empty_task_uses_development_and_selected_task_uses_mapping(self, get):
        """Пустое значение означает разработку, выбранное берётся из связи."""

        from api.clockify import ClockifyAPI

        response = Mock(ok=True)
        response.json.return_value = [
            self.create_time_entry("empty", None),
            self.create_time_entry("review", "clockify-review"),
        ]
        get.return_value = response
        db = Mock()
        db.get_default_activity_type_id.return_value = 9
        db.get_activity_type_id.return_value = 57
        db.get_user_by.return_value = {"id": 1}
        db.has_time_entry.return_value = False
        clock = ClockifyAPI.__new__(ClockifyAPI)
        clock.base_url = "https://clockify.example"
        clock.time_entries_url = "/entries"
        clock.token = "token"
        clock.db = db
        clock.get_tags = Mock(return_value=[Tag(id="tag", title="51906 Работа")])

        result = clock.get_activities()

        self.assertEqual(
            [activity.activity_type_id for activity in result],
            [9, 57],
        )

    @patch("api.clockify.requests.get")
    def test_unknown_selected_activity_is_skipped(self, get):
        """Несинхронизированный непустой Task не маскируется разработкой."""

        from api.clockify import ClockifyAPI

        response = Mock(ok=True)
        response.json.return_value = [
            self.create_time_entry("unknown", "unknown-activity")
        ]
        get.return_value = response
        db = Mock()
        db.get_default_activity_type_id.return_value = 9
        db.get_activity_type_id.return_value = None
        db.get_user_by.return_value = {"id": 1}
        clock = ClockifyAPI.__new__(ClockifyAPI)
        clock.base_url = "https://clockify.example"
        clock.time_entries_url = "/entries"
        clock.token = "token"
        clock.db = db
        clock.get_tags = Mock(return_value=[Tag(id="tag", title="51906 Работа")])

        self.assertEqual(clock.get_activities(), [])

    def create_time_entry(self, entry_id: str, activity_id: str | None) -> dict:
        """Создаёт ответ Clockify для теста преобразования.

        Args:
            entry_id: Идентификатор записи времени.
            activity_id: Идентификатор выбранной деятельности Clockify.

        Returns:
            Представление записи времени Clockify.
        """

        return {
            "id": entry_id,
            "userId": "user",
            "projectId": "vetro",
            "taskId": activity_id,
            "tagIds": ["tag"],
            "description": "Работа",
            "timeInterval": {
                "start": datetime(2026, 11, 12, 10).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end": datetime(2026, 11, 12, 11).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        }
