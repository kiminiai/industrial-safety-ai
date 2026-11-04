"""MySQL-first database boundary. No implicit SQLite production fallback."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
import re
import os
from sqlalchemy import create_engine, event, insert, select, text, func
from sqlalchemy.engine import make_url, URL
from sqlalchemy.exc import SQLAlchemyError
from .tables import metadata, schema_versions, operation_locks, SCHEMA_VERSION
from .schema_validation import verify_schema

WRITE_GATE = "runtime-write-gate-v2"

def database_url_from_env():
    """Use either a private URL or individual fields (special characters stay intact)."""
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    required = ("MYSQL_HOST", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD")
    if not all(os.environ.get(k) for k in required):
        raise ValueError("Set DATABASE_URL or MYSQL_HOST, MYSQL_DATABASE, MYSQL_USER and MYSQL_PASSWORD privately.")
    try:
        port = int(os.environ.get("MYSQL_PORT", "3306"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError as exc:
        raise ValueError("MYSQL_PORT must be between 1 and 65535.") from exc
    return URL.create("mysql+pymysql", username=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"], host=os.environ["MYSQL_HOST"], port=port,
        database=os.environ["MYSQL_DATABASE"], query={"charset": "utf8mb4"})



def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CompatRow(dict):
    """Dictionary row with positional reads for legacy verification scripts."""
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


class Result:
    def __init__(self, result):
        self.result = result
        self.rowcount = result.rowcount
    def fetchone(self):
        r = self.result.mappings().fetchone()
        return CompatRow(r) if r is not None else None
    def fetchall(self):
        return [CompatRow(r) for r in self.result.mappings().all()]
    def __iter__(self):
        return iter(self.fetchall())
    def scalar(self):
        return self.result.scalar()


def _legacy_sql(sql: str, params):
    """Only for trusted legacy CLI/tests. Values are always bound parameters.

    Application queries use Core expressions; never accept SQL from an API user.
    This converter does not substitute question marks inside quoted SQL literals.
    """
    values = list(params or ())
    out, quote, i, n = [], None, 0, 0
    while i < len(sql):
        ch = sql[i]
        if quote:
            out.append(ch)
            if ch == quote:
                if i + 1 < len(sql) and sql[i+1] == quote:
                    out.append(sql[i+1]); i += 1
                else: quote = None
        elif ch in "'\"`":
            quote = ch; out.append(ch)
        elif ch == '?':
            out.append(f':p{n}'); n += 1
        else:
            out.append(ch)
        i += 1
    if n != len(values):
        raise ValueError('SQL parameter count mismatch.')
    return text(''.join(out)), {f'p{i}': value for i, value in enumerate(values)}


class Session:
    def __init__(self, connection):
        self.connection = connection
        self.dialect = connection.dialect.name
    def execute(self, statement, parameters=None):
        if isinstance(statement, str):
            statement, parameters = _legacy_sql(statement, parameters)
        return Result(self.connection.execute(statement, parameters or {}))
    def executemany(self, statement, rows):
        rows = list(rows)
        if not rows: return None
        if isinstance(statement, str):
            converted = [_legacy_sql(statement, r) for r in rows]
            statement, payload = converted[0][0], [r[1] for r in converted]
        else: payload = rows
        return Result(self.connection.execute(statement, payload))


def insert_if_absent(session: Session, table, values, key_columns):
    """Locks the unique key even if another request is currently inserting it.

    Unlike INSERT IGNORE, this never ignores other integrity/data errors.
    """
    if session.dialect == 'mysql':
        from sqlalchemy.dialects.mysql import insert as dialect_insert
        stmt = dialect_insert(table).values(**values)
        stmt = stmt.on_duplicate_key_update(**{key_columns[0]: table.c[key_columns[0]]})
    elif session.dialect == 'sqlite':  # Explicit offline test double only
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
        stmt = dialect_insert(table).values(**values).on_conflict_do_nothing(index_elements=key_columns)
    else:
        raise RuntimeError('Unsupported database dialect.')
    session.execute(stmt)


def acquire_operation_lock(session: Session, key: str):
    insert_if_absent(session, operation_locks, {'lock_key': key}, ['lock_key'])
    session.execute(select(operation_locks).where(operation_locks.c.lock_key == key).with_for_update()).fetchone()


class Database:
    def __init__(self, url: str | URL, *, _test_sqlite=False):
        try:
            parsed = make_url(str(url)) if not isinstance(url, URL) else url
        except Exception as exc:
            raise ValueError('DATABASE_URL must be a mysql+pymysql URL, not a SQLite path.') from exc
        self.path = None
        self.is_test = _test_sqlite
        if parsed.drivername == 'sqlite' and _test_sqlite:
            if not parsed.database or parsed.database == ':memory:':
                raise ValueError('Offline tests require a temporary SQLite file.')
            self.path = parsed.database
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self.engine = create_engine(parsed, connect_args={'check_same_thread': False, 'timeout': 10})
            @event.listens_for(self.engine, 'connect')
            def _sqlite_connect(connection, record):
                connection.isolation_level = None
                cur = connection.cursor(); cur.execute('PRAGMA foreign_keys=ON'); cur.execute('PRAGMA busy_timeout=10000'); cur.close()
        elif parsed.drivername == 'mysql+pymysql':
            if not parsed.database or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}', parsed.database):
                raise ValueError('An explicit safe MySQL database name is required.')
            if not parsed.username or not parsed.password:
                raise ValueError('Use a dedicated MySQL account with a nonempty password.')
            query = dict(parsed.query)
            if query.get('charset', 'utf8mb4') != 'utf8mb4':
                raise ValueError('utf8mb4 is required to preserve Korean and Unicode source values.')
            parsed = parsed.update_query_dict({'charset': 'utf8mb4'})
            self.engine = create_engine(parsed, pool_pre_ping=True, pool_recycle=1800,
                pool_size=5, max_overflow=5, pool_timeout=10, isolation_level='REPEATABLE READ',
                connect_args={'connect_timeout': 5, 'read_timeout': 30, 'write_timeout': 30},
                hide_parameters=True)
        else:
            raise ValueError('Runtime storage is MySQL only. SQLite is permitted solely via Database.for_test().')
        self.dialect = self.engine.dialect.name

    @classmethod
    def for_test(cls, path):
        return cls(URL.create('sqlite', database=str(Path(path).resolve())), _test_sqlite=True)

    def validate_server(self, connection):
        if self.dialect != 'mysql': return
        version = str(connection.exec_driver_sql('SELECT VERSION()').scalar())
        match = re.match(r'^(\d+)\.(\d+)\.(\d+)', version)
        if not match or 'mariadb' in version.lower() or tuple(map(int, match.groups())) < (8,4,0):
            raise RuntimeError('MySQL 8.4+ is required; a MariaDB test is not a MySQL verification.')
        mode = str(connection.exec_driver_sql('SELECT @@SESSION.sql_mode').scalar())
        if not {'STRICT_TRANS_TABLES','STRICT_ALL_TABLES'}.intersection(mode.split(',')):
            raise RuntimeError('MySQL strict SQL mode is required to prevent silent truncation.')

    def initialize(self):
        """Explicit schema setup, not automatic DDL per web worker.

        MySQL DDL commits implicitly. A session-level advisory lock serializes the
        idempotent bootstrap. Data migration is a separate atomic transaction.
        """
        with self.engine.connect() as connection:
            self.validate_server(connection)
            locked = False
            try:
                if self.dialect == 'mysql':
                    # Server-wide name is intentional: schema creation is rare.
                    locked = connection.exec_driver_sql("SELECT GET_LOCK('kimjangjeon_schema_v2', 15)").scalar() == 1
                    if not locked: raise RuntimeError('Schema initialization lock unavailable.')
                connection.commit()
                verify_schema(connection, allow_partial=True)
                from sqlalchemy import inspect
                if "schema_versions" in inspect(connection).get_table_names():
                    existing = list(connection.execute(select(schema_versions.c.version)).scalars())
                    if any(v != SCHEMA_VERSION for v in existing):
                        raise RuntimeError("Existing schema version requires a reviewed migration, not bootstrap.")
                connection.commit()
                metadata.create_all(connection)
                verify_schema(connection)
                connection.commit()
                with connection.begin():
                    s = Session(connection)
                    insert_if_absent(s, schema_versions,
                        {'version': SCHEMA_VERSION, 'applied_at': now()}, ['version'])
                    insert_if_absent(s, operation_locks, {'lock_key': WRITE_GATE}, ['lock_key'])
            finally:
                if locked:
                    connection.exec_driver_sql("SELECT RELEASE_LOCK('kimjangjeon_schema_v2')")
                    connection.commit()

    def check_ready(self, *, deep=False):
        with self.engine.connect() as c:
            self.validate_server(c)
            if deep:
                verify_schema(c)
            version = c.execute(select(func.max(schema_versions.c.version))).scalar()
            if version != SCHEMA_VERSION:
                raise RuntimeError('Database schema version does not match this backend.')
            if c.execute(select(operation_locks.c.lock_key).where(operation_locks.c.lock_key == WRITE_GATE)).scalar() is None:
                raise RuntimeError('Database maintenance gate is not initialized.')

    @contextmanager
    def session(self, *, write=False, exclusive=False) -> Iterator[Session]:
        if exclusive and not write:
            raise ValueError("Exclusive maintenance sessions must be write sessions.")
        with self.engine.connect() as c:
            try:
                if self.dialect == 'sqlite':
                    c.exec_driver_sql('BEGIN IMMEDIATE' if write else 'BEGIN')
                else:
                    c.begin()
                    if write:
                        # Normal writes share this row lock; migration/restore takes
                        # an exclusive lock before it checks that the target is empty.
                        gate = select(operation_locks.c.lock_key).where(operation_locks.c.lock_key == WRITE_GATE)
                        if c.execute(gate.with_for_update(read=not exclusive)).scalar() is None:
                            raise RuntimeError("Missing maintenance gate; fail closed.")
                yield Session(c)
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def close(self):
        self.engine.dispose()
