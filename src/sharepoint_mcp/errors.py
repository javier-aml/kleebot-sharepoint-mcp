"""Error con un código estable y un mensaje que se puede mostrar al agente."""


class SharePointError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
