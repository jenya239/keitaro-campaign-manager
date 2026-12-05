from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

_WIPE = (
    "TRUNCATE TABLE offer_links, stream_mirrors, sync_operations, "
    "campaign_mirrors RESTART IDENTITY CASCADE"
)


def make_engine(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True)


def assert_test_database(database_url: str) -> None:
    name = make_url(database_url).database or ""
    if not name.endswith("_test"):
        message = (
            f"Refusing to wipe database {name or '(unnamed)'!r}. "
            "A wipe is allowed only when the database name ends with _test."
        )
        raise RuntimeError(message)


def wipe_tables(connection: Connection) -> None:
    assert_test_database(connection.engine.url.render_as_string(hide_password=False))
    connection.execute(text(_WIPE))


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)
