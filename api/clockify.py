import logging
from datetime import datetime
from http import HTTPStatus

import requests
from colorama import Fore
from tqdm import tqdm

from classes import Activity, ClockifyActivity, ClockifyProject, Tag
from config import ClockifyConfig, config
from exceptions import InvalidToken
from utils import format_hours, parse_task_id, time_to_hour

from .constants import REQUEST_TIMEOUT

logger = logging.getLogger(__name__)


class ClockifyAPI(ClockifyConfig):
    """API клиент для взаимодействия с Clockify.

    Позволяет получать активности, теги, проекты ветро и помечать активности затрканными.
    """
    def __init__(self, token: str, db, redmine_api=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.db = db
        self.redmine_api = redmine_api
        self.token = self._check_token(token)

    def get_activities(self, is_updating=False, **kwargs) -> list[Activity]:
        """
        Получает с сервера Clockify активности за определнный период
            start: datetime - Начальная дата (обязательно)
            end: datetime - Конечная дата (обязательно)
            page: int - Номер страницы
            page-size: int - Размер страницы (по умолчанию 50)
        """
        time_entries_url = self.time_entries_url
        resp = requests.get(
            self.base_url + time_entries_url,
            params=kwargs,
            headers={"X-API-KEY": self.token},
            timeout=REQUEST_TIMEOUT,
        )
        if not resp.ok:
            logger.error(f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}")
            resp.raise_for_status()
        activities = resp.json()
        if not activities:
            return []
        logger.info(f"Получено задач: {len(activities)}")
        time_worked_out_total = 0

        tags = self.get_tags(is_updating=is_updating)
        if not tags:
            logger.info(f"{Fore.YELLOW}В базе данных нет тегов! Обновите БД при помощи флага -i [--init-db]{Fore.RESET}")
            return []
        tags_by_id = {tag.id: tag for tag in tags}
        default_activity_type_id = self.db.get_default_activity_type_id()
        if default_activity_type_id is None:
            logger.error(
                "Не найдена деятельность «Разработка». Обновите данные флагом -i"
            )
            return []

        result = []
        for activity in tqdm(activities, desc="Парсинг задач"):
            if not activity.get("tagIds"):
                logger.info(f'{activity["timeInterval"]["start"]}: {activity["description"]} - У задачи нет тегов')
                continue
            for tag_id in activity.get("tagIds", {"tagIds": []}):
                start = datetime.strptime(activity["timeInterval"]["start"], config.DATETIME_FORMAT)
                end = datetime.strptime(activity["timeInterval"]["end"], config.DATETIME_FORMAT) if activity["timeInterval"]["end"] else None
                time_worked_out_total += time_to_hour((end if end else datetime.utcnow()) - start)
                

                tag = tags_by_id.get(tag_id)

                if not tag:
                    tag = self.get_tags(True, tag_id=tag_id)
                    if isinstance(tag, Tag):
                        self.db.insert_tags([tag])
                        tags_by_id[tag.id] = tag
                        try:
                            task_id = parse_task_id(tag.title)
                        except Exception as e:
                            logger.error(f"При обновлении тега произошла ошибка: {e}\nПопробуйте обновить флагом -i [--init-db]")
                            continue
                        if not self.redmine_api:
                            logger.error("Не передан RedmineAPI для обновления задачи по новому тегу")
                            continue
                        task = self.redmine_api.get_issue(task_id)
                        if task:
                            self.db.insert_tasks([task])
                    else:
                        logger.error(f"{Fore.RED} Тег не найден: {tag_id}{Fore.RESET}")
                        continue
                else:
                    task_id = parse_task_id(tag.title)

                author = self.db.get_user_by("clockify_user_id", activity["userId"])
                if not author:
                    logger.error(f"Не найден автор активности {activity['id']}")
                    continue

                clockify_activity_id = activity.get("taskId")
                activity_type_id = (
                    self.db.get_activity_type_id(
                        activity["projectId"],
                        clockify_activity_id,
                    )
                    if clockify_activity_id
                    else default_activity_type_id
                )
                if activity_type_id is None:
                    logger.error(
                        "%s: выбранная деятельность Clockify %s не связана с Redmine. "
                        "Обновите данные флагом -i",
                        activity["timeInterval"]["start"],
                        clockify_activity_id,
                    )
                    continue

                result.append(
                    Activity(
                        id=activity["id"],
                        tag_id=tag_id,
                        task_id=task_id,
                        project_id=activity["projectId"],
                        activity_type_id=activity_type_id,
                        description=activity["description"],
                        time_spent=time_to_hour((end if end else datetime.utcnow()) - start),
                        date_start=start,
                        date_end=end,
                        is_tracked=self.db.has_time_entry(
                            activity["id"],
                            start.date(),
                        ),
                        author_id=author["id"]
                    )
                )
        logger.info(f"Сохранено задач: {len(result)}")
        logger.info(f"Отработано часов: {format_hours(time_worked_out_total)}")
        return result
    

    def get_tags(
        self,
        is_updating: bool = False,
        tag_id: str = "",
        **kwargs,
    ) -> list[Tag] | Tag | None:
        """Получает теги Clockify или один тег по идентификатору.

        Args:
            is_updating: Загрузить актуальные данные из Clockify вместо локальной БД.
            tag_id: Идентификатор одного тега Clockify.
            **kwargs: Дополнительные query-параметры API Clockify.

        Returns:
            Список тегов, один тег, если задан tag_id, или None, если тег не найден.
        """

        if is_updating:
            if tag_id:
                resp = requests.get(
                    f"{self.base_url}{self.tags_url}/{tag_id}",
                    headers={"X-API-KEY": self.token},
                    timeout=REQUEST_TIMEOUT,
                )
                if resp.status_code == HTTPStatus.NOT_FOUND:
                    return None
                if not resp.ok:
                    logger.error(
                        f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}"
                    )
                    resp.raise_for_status()
                tag = resp.json()
                return Tag(id=tag["id"], title=tag["name"])

            page = 1
            page_size = int(kwargs.get("page-size", self.page_size))
            result = []
            while True:
                params = {
                    "sort-column": "name",
                    "sort-order": "descending",
                    **kwargs,
                    "page": page,
                    "page-size": page_size,
                }
                resp = requests.get(
                    self.base_url + self.tags_url,
                    params=params,
                    headers={"X-API-KEY": self.token},
                    timeout=REQUEST_TIMEOUT,
                )
                if not resp.ok:
                    logger.error(f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}")
                    resp.raise_for_status()
                tags = resp.json()

                for tag in tags:
                    clockify_tag = Tag(
                        id=tag["id"],
                        title=tag["name"]
                    )
                    result.append(clockify_tag)

                if len(tags) < page_size:
                    break
                page += 1

            logger.debug(f"{Fore.YELLOW}Получено тегов: {len(result)}.{Fore.RESET}")
            return result
        return self.db.get_tags()
    
    def get_projects(self) -> list[ClockifyProject]:
        """Получает все активные проекты рабочего пространства Clockify.

        Returns:
            Активные проекты, доступные для учёта времени.
        """

        result = []
        page = 1
        while True:
            resp = requests.get(
                self.base_url + self.projects_url,
                params={
                    "archived": False,
                    "page": page,
                    "page-size": self.page_size,
                },
                headers={"X-API-KEY": self.token},
                timeout=REQUEST_TIMEOUT,
            )
            if not resp.ok:
                logger.error(f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}")
                resp.raise_for_status()
            projects = resp.json()
            result.extend(
                ClockifyProject(id=project["id"], title=project["name"])
                for project in projects
                if not project.get("archived")
            )
            if len(projects) < self.page_size:
                return result
            page += 1

    def get_project_activities(self, project_id: str) -> list[ClockifyActivity]:
        """Получает активные и завершённые Tasks проекта как деятельности.

        Args:
            project_id: Идентификатор проекта Clockify.

        Returns:
            Все найденные деятельности проекта.
        """

        result = {}
        for is_active in (True, False):
            page = 1
            while True:
                resp = requests.get(
                    self.base_url + self.tasks_url(project_id),
                    params={
                        "is-active": is_active,
                        "page": page,
                        "page-size": self.page_size,
                    },
                    headers={"X-API-KEY": self.token},
                    timeout=REQUEST_TIMEOUT,
                )
                if not resp.ok:
                    logger.error(
                        f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}"
                    )
                    resp.raise_for_status()
                activities = resp.json()
                for activity in activities:
                    result[activity["id"]] = ClockifyActivity(
                        id=activity["id"],
                        project_id=project_id,
                        title=activity["name"],
                        is_active=activity["status"] == "ACTIVE",
                    )
                if len(activities) < self.page_size:
                    break
                page += 1
        return list(result.values())

    def create_project_activity(
        self,
        project_id: str,
        title: str,
    ) -> ClockifyActivity:
        """Создаёт деятельность внутри проекта Clockify.

        Args:
            project_id: Идентификатор проекта Clockify.
            title: Название деятельности Redmine.

        Returns:
            Созданная деятельность Clockify.

        Raises:
            requests.HTTPError: Clockify отклонил создание деятельности.
        """

        resp = requests.post(
            self.base_url + self.tasks_url(project_id),
            params={"contains-assignee": False},
            json={"name": title, "status": "ACTIVE"},
            headers={"X-API-KEY": self.token},
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code != HTTPStatus.CREATED:
            logger.error(f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}")
            resp.raise_for_status()
        activity = resp.json()
        return ClockifyActivity(
            id=activity["id"],
            project_id=project_id,
            title=activity["name"],
        )

    def update_project_activity(
        self,
        activity: ClockifyActivity,
        title: str,
        is_active: bool,
    ) -> ClockifyActivity:
        """Обновляет название и доступность деятельности в Clockify.

        Args:
            activity: Изменяемая деятельность Clockify.
            title: Актуальное название из Redmine.
            is_active: Доступность деятельности для выбора.

        Returns:
            Обновлённая деятельность Clockify.

        Raises:
            requests.HTTPError: Clockify отклонил обновление деятельности.
        """

        resp = requests.put(
            f"{self.base_url}{self.tasks_url(activity.project_id)}/{activity.id}",
            params={"contains-assignee": False},
            json={
                "name": title,
                "status": "ACTIVE" if is_active else "DONE",
            },
            headers={"X-API-KEY": self.token},
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code != HTTPStatus.OK:
            logger.error(f"Ошибка ClockifyAPI: {resp.text} {resp.status_code}")
            resp.raise_for_status()
        updated = resp.json()
        return ClockifyActivity(
            id=updated["id"],
            project_id=activity.project_id,
            title=updated["name"],
            activity_type_id=activity.activity_type_id,
            is_active=updated["status"] == "ACTIVE",
        )

    def _check_token(self, token: str) -> str:
        """Проверяет токен"""
        resp = requests.get(
            self.base_url + self.user_url,
            headers={"X-API-KEY": token},
            timeout=REQUEST_TIMEOUT,
        )
        if not resp.ok:
            logger.error(resp.text)
            raise InvalidToken
        resp = resp.json()
        logger.debug({"id": resp["id"], "email": resp["email"], "name": resp["name"]})
        return token
    
    def get_user(self):
        """Получает нужные данные пользователя с сервера Clockify"""
        resp = requests.get(
            self.base_url + self.user_url,
            headers={"X-API-KEY": self.token},
            timeout=REQUEST_TIMEOUT,
        )
        if not resp.ok:
            logger.error(resp.text)
            raise requests.exceptions.RequestException(Fore.RED + "Ошибка запроса." + Fore.RESET)
        json = resp.json()
        return {
            "id": json['id'],
            "workspace_id": json['activeWorkspace'],
            "email": json["email"],
            "username": json["name"]
        }

    def getenvs(self):
        """Получает нужные USER_ID и WORKSPACE_ID с сервера Clockify"""
        user = self.get_user()
        with open(config.ENV_TXT, "w") as file:
            try:
                file.write(f"USER_ID={user['id']}\nWORKSPACE_ID={user['workspace_id']}")
                logger.info(f"{Fore.GREEN}Необходимые переменные были сохранены в файл {config.ENV_TXT}{Fore.RESET}")
            except Exception as e:
                logger.error(f"{Fore.RED}Не удалось сохранить необходимые переменные.{Fore.RESET}")
                raise e
