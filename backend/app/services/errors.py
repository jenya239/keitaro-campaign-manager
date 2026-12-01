from app.integrations.keitaro.errors import (
    KeitaroError,
    KeitaroNotConfigured,
    KeitaroNotFound,
    KeitaroRejected,
)


class ServiceError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        *,
        details: dict[str, object] | None = None,
        attention: bool = False,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        self.attention = attention
        super().__init__(message)


def translate_keitaro(exc: KeitaroError) -> ServiceError:
    if isinstance(exc, KeitaroNotFound):
        return ServiceError("not_found", str(exc), 404)
    if isinstance(exc, KeitaroNotConfigured):
        return ServiceError(exc.code, str(exc), 503)
    if isinstance(exc, KeitaroRejected):
        return ServiceError("keitaro_rejected", str(exc), 502)
    return ServiceError("keitaro_unavailable", str(exc), 502)
