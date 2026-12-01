class KeitaroError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int | None = None) -> None:
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class KeitaroNotFound(KeitaroError):
    def __init__(self, message: str = "Keitaro resource was not found.") -> None:
        super().__init__("not_found", message, status_code=404)


class KeitaroRejected(KeitaroError):
    def __init__(self, message: str, *, status_code: int | None = 400) -> None:
        super().__init__("keitaro_rejected", message, status_code=status_code)


class KeitaroUnavailable(KeitaroError):
    def __init__(
        self, message: str = "Keitaro is unavailable.", *, status_code: int | None = None
    ) -> None:
        super().__init__("keitaro_unavailable", message, status_code=status_code)


class KeitaroNotConfigured(KeitaroError):
    def __init__(self) -> None:
        super().__init__(
            "keitaro_not_configured",
            "KEITARO_URL and KEITARO_API_KEY are required when KEITARO_MODE=real.",
            status_code=503,
        )
