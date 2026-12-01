import logging

_REDACT_HEADERS = ("api-key", "authorization", "cookie")


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage().lower()
        for header in _REDACT_HEADERS:
            if header in message and len(message) > 80:
                record.msg = "log line redacted because it mentioned a credential header"
                record.args = ()
                break
        return True


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    handler.addFilter(_RedactFilter())
    root.addHandler(handler)
    root.setLevel(level.upper())
    # httpx logs request URLs at INFO. Keep it at WARNING so a query string cannot leak.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
