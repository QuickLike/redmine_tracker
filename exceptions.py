class InvalidToken(Exception):
    def __init__(self, *args):
        pass

    def __str__(self):
        return "Токен недействителен"
