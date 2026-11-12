from dataclasses import dataclass
from datetime import datetime


@dataclass
class Activity:
    """Описывает одну трудозатрату, полученную из Clockify.

    Attributes:
        id: Идентификатор записи времени Clockify.
        author_id: Идентификатор локального пользователя.
        activity_type_id: Идентификатор деятельности Redmine.
        task_id: Номер задачи Redmine.
        tag_id: Идентификатор тега Clockify.
        description: Комментарий к трудозатрате.
        project_id: Идентификатор проекта Clockify.
        time_spent: Продолжительность в часах.
        date_start: Дата и время начала работы.
        date_end: Дата и время окончания работы.
        is_tracked: Признак переноса трудозатраты в Redmine.
    """

    id: str
    author_id: int
    activity_type_id: int
    task_id: int
    tag_id: str
    description: str
    project_id: str
    time_spent: float
    date_start: datetime
    date_end: datetime | None = None
    is_tracked: bool = False

    def __str__(self):
        return f'({self.task_id}) - "{self.description}"'[:60]


@dataclass
class AggregatedActivity(Activity):
    """Представляет несколько активностей Clockify одной записью Redmine."""

    source_activities: tuple[Activity, ...] = ()


@dataclass
class Tag:
    id: str
    title: str

    def __str__(self):
        return self.title
    

@dataclass
class ActivityType:
    """Деятельность для трудозатрат Redmine.

    Attributes:
        id: Идентификатор деятельности Redmine.
        title: Отображаемое название деятельности.
    """

    id: int
    title: str

    def __str__(self):
        return self.title
    
@dataclass
class ClockifyProject:
    """Проект Clockify, в котором доступны деятельности.

    Attributes:
        id: Идентификатор проекта Clockify.
        title: Отображаемое название проекта.
    """

    id: str
    title: str

    def __str__(self):
        return self.title


@dataclass
class ClockifyActivity:
    """Представление деятельности Redmine внутри проекта Clockify.

    Attributes:
        id: Идентификатор Task в Clockify.
        project_id: Идентификатор проекта Clockify.
        title: Отображаемое название деятельности.
        activity_type_id: Идентификатор деятельности Redmine.
        is_active: Доступность деятельности для выбора в Clockify.
    """

    id: str
    project_id: str
    title: str
    activity_type_id: int | None = None
    is_active: bool = True


@dataclass
class Task:
    id: int
    subject: str
    description: str
    status: str
    priority: str
    author: str
    tracker: str
    project: str

    def __str__(self):
        return f"#{self.id}: {self.subject}"
