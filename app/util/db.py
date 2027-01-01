import pathlib
import sqlite3
from urllib.parse import unquote

from sqlalchemy import URL, create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool
from sqlmodel import Session

from app.internal.env_settings import DBSettings, Settings
from app.util.log import logger


def warn_default_postgres_password(db: DBSettings) -> None:
    if db.use_postgres and db.postgres_password == "password":
        logger.warning(
            "Postgres is using the default password 'password'. Set ABR_DB__POSTGRES_PASSWORD unless the database is on a private network."
        )


def postgres_url(db: DBSettings) -> URL:
    return URL.create(
        "postgresql+psycopg2",
        # these used to go into a URL string, so existing configs percent-encode them
        username=unquote(db.postgres_user),
        password=unquote(db.postgres_password),
        host=db.postgres_host,
        port=db.postgres_port,
        database=db.postgres_db,
        query={"sslmode": db.postgres_ssl_mode},
    )


# Async endpoints use the sync session on the event loop. With a bounded pool,
# a checkout there blocks the whole loop while every connection is held by
# requests that need the loop to finish, so the server wedges (#251). NullPool
# opens a connection per checkout, so a checkout never waits.
db = Settings().db
warn_default_postgres_password(db)
if db.use_postgres:
    engine = create_engine(postgres_url(db), poolclass=NullPool)
else:
    sqlite_path = Settings().get_sqlite_path()
    engine = create_engine(f"sqlite+pysqlite:///{sqlite_path}", poolclass=NullPool)

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection: sqlite3.Connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        # The busy timeout makes concurrent writers wait instead of failing
        # with "database is locked".
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    # WAL lets readers proceed while a write is in flight. It is stored in the
    # database file, so setting it once is enough.
    # The database holds every secret in plaintext, so keep it private.
    pathlib.Path(sqlite_path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # an existing database keeps its mode, so backup tools that read it keep working
    new_database = not pathlib.Path(sqlite_path).exists()
    with engine.connect() as conn:
        try:
            conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        except OperationalError:
            # Some network filesystems do not support WAL; the busy timeout
            # still serializes writers there.
            pass
    if new_database:
        for suffix in ("", "-wal", "-shm"):
            try:
                pathlib.Path(sqlite_path + suffix).chmod(0o600)
            except OSError:
                # missing sibling, read-only or foreign-owned mount: not fatal
                pass


def get_session():
    with Session(engine) as session:
        yield session
