"""Синхронизация деятельностей Redmine с Tasks проектов Clockify."""

import logging

from classes import ActivityType

logger = logging.getLogger(__name__)


class ActivityTypeSyncService:
    """Поддерживает одинаковый набор деятельностей во всех проектах Clockify.

    Attributes:
        clock: API-клиент Clockify.
        db: Локальная база соответствий деятельностей.
    """

    def __init__(self, clock, db):
        """Инициализирует сервис синхронизации.

        Args:
            clock: API-клиент Clockify.
            db: Локальная база приложения.
        """

        self.clock = clock
        self.db = db

    def sync(self, activity_types: list[ActivityType]):
        """Синхронизирует деятельности во всех активных проектах Clockify.

        Args:
            activity_types: Актуальные активные деятельности Redmine.
        """

        stored_activities = self.db.get_clockify_activities() or []
        active_type_ids = {activity_type.id for activity_type in activity_types}
        created_count = 0
        updated_count = 0
        disabled_count = 0

        for project in self.clock.get_projects():
            remote_activities = self.clock.get_project_activities(project.id)
            remote_by_id = {activity.id: activity for activity in remote_activities}
            stored_by_type_id = {
                activity.activity_type_id: activity
                for activity in stored_activities
                if activity.project_id == project.id
            }
            claimed_ids = set()
            synchronized = []

            for activity_type in activity_types:
                relation = stored_by_type_id.get(activity_type.id)
                clockify_activity = remote_by_id.get(relation.id) if relation else None
                if not clockify_activity:
                    clockify_activity = next(
                        (
                            activity
                            for activity in sorted(
                                remote_activities,
                                key=lambda item: not item.is_active,
                            )
                            if activity.title == activity_type.title
                            and activity.id not in claimed_ids
                        ),
                        None,
                    )
                if not clockify_activity:
                    clockify_activity = self.clock.create_project_activity(
                        project.id,
                        activity_type.title,
                    )
                    created_count += 1
                elif (
                    clockify_activity.title != activity_type.title
                    or not clockify_activity.is_active
                ):
                    clockify_activity.activity_type_id = activity_type.id
                    clockify_activity = self.clock.update_project_activity(
                        clockify_activity,
                        activity_type.title,
                        True,
                    )
                    updated_count += 1

                clockify_activity.activity_type_id = activity_type.id
                clockify_activity.is_active = True
                claimed_ids.add(clockify_activity.id)
                synchronized.append(clockify_activity)

            for relation in stored_by_type_id.values():
                if relation.activity_type_id in active_type_ids:
                    continue
                if (
                    (clockify_activity := remote_by_id.get(relation.id))
                    and clockify_activity.is_active
                ):
                    clockify_activity.activity_type_id = relation.activity_type_id
                    self.clock.update_project_activity(
                        clockify_activity,
                        clockify_activity.title,
                        False,
                    )
                    disabled_count += 1
                relation.is_active = False
                synchronized.append(relation)
                claimed_ids.add(relation.id)

            for clockify_activity in remote_activities:
                if clockify_activity.is_active and clockify_activity.id not in claimed_ids:
                    self.clock.update_project_activity(
                        clockify_activity,
                        clockify_activity.title,
                        False,
                    )
                    disabled_count += 1

            self.db.insert_clockify_activities(synchronized)

        logger.info(
            "Деятельности Clockify синхронизированы: создано %s, обновлено %s, "
            "отключено %s",
            created_count,
            updated_count,
            disabled_count,
        )
