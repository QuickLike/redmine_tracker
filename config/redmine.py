REDMINE_ISSUE_URL_TEMPLATE = "https://redmine.sbps.ru/issues/{issue_id}"


class RedmineConfig:
    def __init__(self):
        self.base_url = "https://redmine.sbps.ru"
        self.time_entries_url = "/time_entries.json"
        self.my_account_url = "/my/account.json"
        self.datetime_format = "%Y-%m-%d"
        self.time_entry_activities = "/enumerations/time_entry_activities.json"
        self.issue = "/issues/{id}.json"
        self.issues = "/issues.json"
