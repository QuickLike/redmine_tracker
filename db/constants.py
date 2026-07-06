"""Константы слоя базы данных."""

USER_LOOKUP_FIELDS = frozenset(
    {
        "id",
        "clockify_user_id",
        "redmine_user_id",
        "clockify_email",
        "clockify_username",
        "redmine_email",
        "redmine_username",
    }
)
