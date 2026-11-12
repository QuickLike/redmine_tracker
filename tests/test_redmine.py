"""Тесты выборочной загрузки задач Redmine."""

from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from api.redmine import RedmineAPI
from classes import Activity


class RedmineAPITestCase(TestCase):
    """Проверяет запрос только необходимых приложению задач."""

    def test_get_issues_requests_only_given_issue_ids(self):
        """Задачи загружаются отдельно и только по номерам тегов Clockify."""
        redmine = RedmineAPI.__new__(RedmineAPI)
        redmine.get_issue = Mock(side_effect=lambda issue_id: issue_id)

        result = redmine.get_issues({60130, 51906})

        self.assertEqual(result, [51906, 60130])
        self.assertEqual(
            [call.args[0] for call in redmine.get_issue.call_args_list],
            [51906, 60130],
        )

    def test_get_issues_skips_unavailable_issue(self):
        """Недоступная задача не мешает загрузить остальные указанные задачи."""
        redmine = RedmineAPI.__new__(RedmineAPI)
        redmine.get_issue = Mock(side_effect=[51906, None])

        self.assertEqual(redmine.get_issues({51906, 60130}), [51906])

    @patch("api.redmine.requests.get")
    def test_get_issue_returns_none_on_timeout(self, get):
        """Сетевой таймаут одной задачи не прерывает обновление БД."""
        get.side_effect = requests.ConnectTimeout("Redmine недоступен")
        redmine = RedmineAPI.__new__(RedmineAPI)
        redmine.base_url = "https://redmine.example/"
        redmine.issue = "issues/{id}.json"
        redmine.token = "token"

        self.assertIsNone(redmine.get_issue(38243))

    @patch("api.redmine.requests.post")
    def test_track_activity_sends_selected_activity_type(self, post):
        """В Redmine отправляется деятельность, выбранная через Task Clockify."""

        response = Mock(ok=True)
        response.json.return_value = {"time_entry": {"id": 42}}
        post.return_value = response
        redmine = RedmineAPI.__new__(RedmineAPI)
        redmine.base_url = "https://redmine.example"
        redmine.time_entries_url = "/time_entries.json"
        redmine.datetime_format = "%Y-%m-%d"
        redmine.token = "token"
        activity = Activity(
            id="clockify-id",
            author_id=1,
            activity_type_id=57,
            task_id=51906,
            tag_id="tag",
            description="Проверил код",
            project_id="vetro",
            time_spent=1,
            date_start=datetime(2026, 11, 12, 10),
            date_end=datetime(2026, 11, 12, 11),
        )

        redmine.track_activities([activity])

        self.assertEqual(
            post.call_args.kwargs["json"]["time_entry"]["activity_id"],
            57,
        )
