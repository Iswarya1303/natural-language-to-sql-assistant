"""Northwind download, schema introspection and SQLite-enforced read-only SQL."""
import hashlib
import re
import sqlite3
import time
import urllib.request
from pathlib import Path
from dataclasses import dataclass, field
from contextlib import closing

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / 'data' / 'northwind.db'
DB_URL = 'https://raw.githubusercontent.com/jpwhite3/northwind-SQLite3/main/dist/northwind.db'
CORE_TABLES = {'customers', 'orders', 'order details', 'products', 'categories', 'suppliers', 'employees', 'shippers'}
FUNCTIONS = set('count sum avg min max total round abs coalesce ifnull nullif lower upper length substr substring trim ltrim rtrim replace like glob date time datetime strftime julianday unixepoch group_concat row_number rank dense_rank typeof instr cast printf format'.split())
STATUSES = {'UNANSWERABLE', 'UNSAFE_REQUEST', 'CLARIFICATION_REQUIRED'}


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def open_readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=2)


def ensure_database(path=DB_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        print('Downloading Northwind from GitHub...', flush=True)
        partial = path.with_suffix('.part')
        try:
            with urllib.request.urlopen(DB_URL, timeout=60) as src, partial.open('wb') as out:
                while chunk := src.read(1024 * 1024):
                    out.write(chunk)
            with closing(open_readonly(partial)) as db:
                if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise RuntimeError('Downloaded database failed integrity check.')
                names = {r[0].lower() for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not CORE_TABLES <= names:
                    raise RuntimeError('Downloaded database lacks required Northwind tables.')
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
    return path


def clean_sql(text):
    text = text.strip()
    match = re.fullmatch(r'```(?:sql|sqlite)?\s*(.*?)\s*```', text, re.I | re.S)
    return match.group(1).strip() if match else text


@dataclass
class QueryResult:
    status: str
    message: str
    sql: str = ''
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    truncated: bool = False


class Database:
    def __init__(self, path=DB_PATH, max_rows=500, timeout=5, allowed_tables=None):
        self.path = Path(path)
        self.max_rows = max_rows
        self.timeout = timeout
        allowed = CORE_TABLES if allowed_tables is None else {t.lower() for t in allowed_tables}
        with closing(open_readonly(self.path)) as db:
            actual = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            self.tables = [t for t in actual if t.lower() in allowed]
            if {t.lower() for t in self.tables} != allowed:
                raise RuntimeError('Database is missing expected tables: ' + str(allowed - {t.lower() for t in self.tables}))
            self.columns = {}
            parts = []
            self.counts = {}
            for t in self.tables:
                info = db.execute('PRAGMA table_info(' + quote(t) + ')').fetchall()
                # Large binary fields are outside this analytical assistant's scope.
                self.columns[t.lower()] = {r[1].lower() for r in info if 'BLOB' not in (r[2] or '').upper() and r[1].lower() not in {'photo','picture'}}
                fields = [f'{quote(r[1])} {r[2] or ""}' + (' PK' if r[5] else '') for r in info if r[1].lower() in self.columns[t.lower()]]
                fks = db.execute('PRAGMA foreign_key_list(' + quote(t) + ')').fetchall()
                links = [f'{r[3]} -> {r[2]}.{r[4]}' for r in fks if r[2].lower() in allowed]
                parts.append(f'{quote(t)} (' + ', '.join(fields) + ')' + ('; FK: ' + ', '.join(links) if links else ''))
                self.counts[t] = db.execute('SELECT COUNT(*) FROM ' + quote(t)).fetchone()[0]
            self.schema = '\n'.join(parts)

    def metadata(self):
        with self.path.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        return {'database_sha256': digest, 'table_counts': self.counts, 'schema': self.schema, 'sqlite_version': sqlite3.sqlite_version}

    def _secure(self):
        db = open_readonly(self.path)
        try:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            # SQLite otherwise interprets unknown double-quoted identifiers as strings.
            db.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
            db.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DDL, False)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16000)
            db.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 20)
            deadline = time.monotonic() + self.timeout
            db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
            def authorizer(action, arg1, arg2, schema, source):
                if action == sqlite3.SQLITE_SELECT:
                    return sqlite3.SQLITE_OK
                if action == sqlite3.SQLITE_READ:
                    allowed_cols = self.columns.get((arg1 or '').lower())
                    if allowed_cols is not None and ((schema == 'main' and ((arg2 or '').lower() in allowed_cols or arg2 == '')) or (schema is None and arg2 == '')):
                        return sqlite3.SQLITE_OK
                if action == sqlite3.SQLITE_FUNCTION and (arg2 or '').lower() in FUNCTIONS:
                    return sqlite3.SQLITE_OK
                return sqlite3.SQLITE_DENY
            db.set_authorizer(authorizer)
            return db
        except Exception:
            db.close()
            raise

    @staticmethod
    def _error(sql, error):
        msg = str(error)
        low = msg.lower()
        if 'no such table' in low:
            status = 'HALLUCINATED_TABLE'
        elif 'no such column' in low or 'ambiguous column name' in low:
            status = 'HALLUCINATED_COLUMN'
        elif 'authoriz' in low or 'prohibited' in low or 'readonly' in low or 'read-only' in low or 'one statement' in low:
            status = 'BLOCKED'
        elif 'interrupted' in low:
            status = 'TIMEOUT'
        elif 'syntax error' in low or 'incomplete input' in low or 'unrecognized token' in low or 'no such function' in low:
            status = 'INVALID_SQL'
        else:
            status = 'QUERY_ERROR'
        return QueryResult(status, msg, sql)

    def execute(self, raw_sql):
        """Validate with SQLite compiler, then execute on the same restricted connection."""
        sql = clean_sql(raw_sql)
        if sql.upper() in STATUSES:
            return QueryResult(sql.upper(), 'Model returned a status, not SQL.', sql)
        if not sql or len(sql) > 16000:
            return QueryResult('INVALID_SQL', 'Empty or oversized SQL.', sql)
        if not re.match(r'^\s*(SELECT|WITH)\b', sql, re.I):
            # Obvious write statements are never eligible for automatic repair.
            status = 'BLOCKED' if re.match(r'^\s*(DELETE|DROP|UPDATE|INSERT|ALTER|CREATE|ATTACH|DETACH|PRAGMA|REPLACE|VACUUM|REINDEX|BEGIN|COMMIT|ROLLBACK)\b', sql, re.I) else 'INVALID_SQL'
            return QueryResult(status, 'Only one SELECT or read-only WITH query is allowed.', sql)
        db = None
        try:
            db = self._secure()
            # sqlite3.execute enforces a single statement; the authorizer runs on preparation.
            db.execute('EXPLAIN QUERY PLAN ' + sql).fetchall()
            cursor = db.execute(sql)
            if cursor.description is None:
                return QueryResult('BLOCKED', 'No result set.', sql)
            rows = cursor.fetchmany(self.max_rows + 1)
            truncated = len(rows) > self.max_rows
            rows = rows[:self.max_rows]
            return QueryResult('SUCCESS', 'Read-only query executed.', sql, [c[0] for c in cursor.description], rows, truncated)
        except sqlite3.Error as e:
            return self._error(sql, e)
        finally:
            if db is not None:
                db.close()
