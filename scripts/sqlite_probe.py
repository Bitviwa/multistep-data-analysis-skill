"""sqlite_probe.py — read-only SQLite introspection and safe exploratory queries."""
from __future__ import annotations

import os
import re
import sqlite3
import time

from pipeline_lib import is_num, to_float, truncate, sanitize


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def connect_ro(path):
    """Open a SQLite database strictly read-only (URI mode=ro + query_only)."""
    p = os.path.abspath(path).replace("\\", "/")
    uri = "file:" + p.replace("?", "%3f").replace("#", "%23") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


def _list_tables(con):
    cur = con.execute(
        "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    return [{"name": r[0], "type": r[1]} for r in cur.fetchall()]


def _table_info(con, table):
    cur = con.execute("PRAGMA table_info(%s)" % _quote_ident(table))
    cols = []
    for r in cur.fetchall():
        # cid, name, type, notnull, dflt_value, pk
        cols.append(
            {
                "name": r[1],
                "declared_type": (r[2] or "").strip() or "ANY",
                "notnull": bool(r[3]),
                "pk": bool(r[5]),
            }
        )
    return cols


def _scalar(con, sql, params=()):
    cur = con.execute(sql, params)
    row = cur.fetchone()
    return row[0] if row else None


def _probe_table(con, table, max_rows=20000):
    info = _table_info(con, table)
    cols = [c["name"] for c in info]
    try:
        n_rows = int(_scalar(con, "SELECT COUNT(*) FROM %s" % _quote_ident(table)) or 0)
    except sqlite3.Error:
        n_rows = 0
    null_counts = {}
    for c in cols:
        try:
            null_counts[c] = int(
                _scalar(
                    con,
                    "SELECT COUNT(*) FROM %s WHERE %s IS NULL"
                    % (_quote_ident(table), _quote_ident(c)),
                )
                or 0
            )
        except sqlite3.Error:
            null_counts[c] = None
    # sample rows
    sample = []
    try:
        cur = con.execute("SELECT * FROM %s LIMIT 5" % _quote_ident(table))
        sample = [list(r) for r in cur.fetchall()]
    except sqlite3.Error:
        pass
    # infer numeric / text columns from sample + declared type
    numeric_cols, text_cols = [], []
    for c in info:
        dt = c["declared_type"].upper()
        declared_num = any(k in dt for k in ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC"))
        declared_txt = any(k in dt for k in ("CHAR", "TEXT", "CLOB", "STR"))
        if declared_num:
            numeric_cols.append(c["name"])
        elif declared_txt:
            text_cols.append(c["name"])
        else:
            # inspect sample values
            vals = []
            for r in sample:
                if cols.index(c["name"]) < len(r):
                    vals.append(r[cols.index(c["name"])])
            vals = [v for v in vals if v is not None]
            if vals and all(is_num(v) for v in vals):
                numeric_cols.append(c["name"])
            else:
                text_cols.append(c["name"])
    return {
        "name": table,
        "rows": n_rows,
        "columns": info,
        "column_names": cols,
        "null_counts": null_counts,
        "numeric_columns": numeric_cols,
        "text_columns": text_cols,
        "sample": sample,
        "truncated": n_rows > max_rows,
    }


def probe_db(path, max_tables=20):
    """Return a compact, JSON-safe profile of one SQLite file."""
    out = {"path": path, "ok": False, "error": None, "tables": [], "size": None}
    try:
        out["size"] = os.path.getsize(path)
    except OSError:
        pass
    try:
        con = connect_ro(path)
    except sqlite3.Error as e:
        out["error"] = "connect_failed: %s" % e
        return out
    try:
        tables = _list_tables(con)
        if len(tables) > max_tables:
            out["warning"] = "table count %d exceeds %d; truncated" % (len(tables), max_tables)
            tables = tables[:max_tables]
        for t in tables:
            try:
                out["tables"].append(_probe_table(con, t["name"]))
            except sqlite3.Error as e:
                out["tables"].append({"name": t["name"], "error": str(e)})
        out["ok"] = True
    except sqlite3.Error as e:
        out["error"] = "probe_failed: %s" % e
    finally:
        try:
            con.close()
        except Exception:
            pass
    return out


def read_table_rows(path, table, limit=50000):
    """Read a table into (columns, rows) for analysis when no CSV is available."""
    con = connect_ro(path)
    try:
        cur = con.execute("SELECT * FROM %s LIMIT %d" % (_quote_ident(table), int(limit)))
        cols = [d[0] for d in cur.description]
        rows = [list(r) for r in cur.fetchall()]
        return cols, rows
    finally:
        try:
            con.close()
        except Exception:
            pass


_SQL_BLOCK_RE = re.compile(r"```(?:sql|sqlite)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)
_SELECT_LINE_RE = re.compile(r"(?im)^\s*(SELECT|WITH)\b.+?;?\s*$")


def extract_task_sql(task_text):
    """Extract explicit SQL statements from task text (code blocks or SELECT lines)."""
    out = []
    if not task_text:
        return out
    for m in _SQL_BLOCK_RE.finditer(task_text):
        block = m.group(1).strip()
        for stmt in [s.strip() for s in block.split(";") if s.strip()]:
            if re.match(r"(?is)^(SELECT|WITH)\b", stmt):
                out.append(stmt)
    for m in _SELECT_LINE_RE.finditer(task_text):
        s = m.group(0).strip().rstrip(";").strip()
        if s and s not in out and len(s) < 2000:
            out.append(s)
    # dedupe by normalized whitespace, keep order
    seen, uniq = set(), []
    for s in out:
        key = re.sub(r"\s+", " ", s).strip().lower()
        if key not in seen:
            seen.add(key)
            uniq.append(s)
    return uniq[:10]


def _run_one(con, db_path, sql, purpose, table=None, max_rows=100):
    rec = {
        "db": os.path.basename(db_path),
        "table": table,
        "purpose": purpose,
        "sql": sql,
        "rows_returned": 0,
        "columns": [],
        "sample": [],
        "error": None,
    }
    t0 = time.time()
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(max_rows) if cols else []
        rec["columns"] = cols
        rec["rows_returned"] = len(rows)
        rec["sample"] = sanitize([list(r) for r in rows[:5]])
    except sqlite3.Error as e:
        rec["error"] = str(e)
    return rec


def run_queries(db_profiles, task_text=""):
    """Run safe exploratory queries + any explicit SQL found in the task text.

    Returns {"databases": [...profiles...], "queries": [...]} .
    """
    queries = []
    for prof in db_profiles:
        path = prof.get("path")
        if not prof.get("ok") or not path:
            continue
        try:
            con = connect_ro(path)
        except sqlite3.Error as e:
            queries.append(
                {"db": os.path.basename(path), "table": None, "purpose": "connect",
                 "sql": None, "error": str(e), "rows_returned": 0, "columns": [], "sample": []}
            )
            continue
        try:
            for t in prof.get("tables", []):
                name = t.get("name")
                if not name or t.get("error"):
                    continue
                qn = _quote_ident(name)
                # count
                queries.append(_run_one(con, path, "SELECT COUNT(*) AS n FROM %s" % qn,
                                        "row_count", table=name))
                # numeric summaries
                for c in (t.get("numeric_columns") or [])[:20]:
                    qc = _quote_ident(c)
                    queries.append(_run_one(
                        con, path,
                        "SELECT COUNT(%s) AS n, AVG(%s) AS mean, MIN(%s) AS min, MAX(%s) AS max FROM %s"
                        % (qc, qc, qc, qc, qn),
                        "numeric_summary", table=name))
                # category counts
                for c in (t.get("text_columns") or [])[:20]:
                    qc = _quote_ident(c)
                    queries.append(_run_one(
                        con, path,
                        "SELECT %s AS value, COUNT(*) AS n FROM %s GROUP BY %s ORDER BY n DESC LIMIT 10"
                        % (qc, qn, qc),
                        "category_counts", table=name))
                # sample rows
                queries.append(_run_one(con, path, "SELECT * FROM %s LIMIT 5" % qn,
                                        "sample_rows", table=name))
            # explicit SQL from task text (read-only guard)
            for stmt in extract_task_sql(task_text):
                low = stmt.strip().lower()
                if re.match(r"^(select|with)\b", low) and not re.search(
                    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma)\b", low
                ):
                    queries.append(_run_one(con, path, stmt, "task_sql", table=None))
                else:
                    queries.append(
                        {"db": os.path.basename(path), "table": None, "purpose": "task_sql",
                         "sql": truncate(stmt, 200), "rows_returned": 0, "columns": [], "sample": [],
                         "error": "rejected_non_readonly_sql"}
                    )
        finally:
            try:
                con.close()
            except Exception:
                pass
    return {"databases": db_profiles, "queries": queries}
