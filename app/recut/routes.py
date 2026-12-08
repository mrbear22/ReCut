"""Таблиця маршрутів HTTP API: модулі з маршрутами (api, agent) додають у неї свої функції, сервер (server.py) лише шукає в ній."""

ROUTES = {}                                                        # (метод, шлях) -> функція(параметри)

def route(method, path):
    def add(fn): ROUTES[method, path] = fn; return fn
    return add
get = lambda path: route("GET", path)
post = lambda path: route("POST", path)

class Reply:
    """Відповідь не-JSON: байти з типом, або файл з диска (з підтримкою Range для відео)."""
    def __init__(self, body=None, ctype="application/json", file=None): self.body, self.ctype, self.file = body, ctype, file
