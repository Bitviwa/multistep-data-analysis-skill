"""ingest.py — read case.json / task.md, locate data files, profile tables and build a data dictionary.

Design goals (P0 robustness):
  * never crash on unknown case.json shapes: scan recursively, try several key aliases;
  * never assume column names or file names: sniff encoding, delimiter, header;
  * always return a structured result with errors/anomalies recorded (partial is OK).
"""
from __future__ import annotations

import csv
import io
import os
import re

from pipeline_lib import (
    HAS_PANDAS, pd, read_json, read_text, to_float, is_num, norm_key, truncate,
    sha256_file, list_files, sanitize,
)
import sqlite_probe

TASK_KEYS = {
    "task", "question", "prompt", "instruction", "instructions", "description", "problem",
    "request", "goal", "objective", "title", "user_request", "query", "brief", "task_description",
    "analysis_request", "research_question",
}
CONTRACT_KEYS = {
    "output_contract", "outputcontract", "outputs_contract", "contract", "expected_outputs",
    "required_outputs", "required_fields", "deliverables", "expected_artifacts", "result_schema",
    "output_schema", "output_fields", "required_output_fields", "output_format", "required_output",
    "output_contract_fields",
}
EVIDENCE_KEYS = {
    "evidence", "evidence_scope", "required_evidence", "evidence_requirements",
    "grading_evidence", "evidence_required", "evidence_scope_required",
}
DICT_KEYS = {
    "data_dictionary", "dictionary", "columns", "schema", "fields", "variables",
    "column_descriptions", "field_descriptions", "data_schema", "column_metadata",
    "field_dictionary", "column_info",
}
CONSTRAINT_KEYS = {"constraints", "limits", "rules", "requirements", "notes"}

DATA_EXTS = {".csv", ".tsv", ".txt", ".dat", ".data", ".xlsx", ".xls"}
DB_EXTS = {".db", ".sqlite", ".sqlite3"}
TARGET_HINTS = ("target", "label", "class", "species", "outcome", "response", "grade", "quality")
GROUP_HINTS = ("group", "category", "type", "species", "class", "label", "treatment", "arm", "cohort")


def _walk(obj, path="$"):
    """Yield (json_path, key, value) for every key in a nested dict/list."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path + "." + str(k), str(k), v
            yield from _walk(v, path + "." + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, "%s[%d]" % (path, i))


def _collect(case, keys):
    """Return list of (json_path, key, value) whose normalized key is in keys."""
    out = []
    if not isinstance(case, (dict, list)):
        return out
    for p, k, v in _walk(case):
        if norm_key(k) in keys:
            out.append((p, norm_key(k), v))
    return out


def _strings_in(v):
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        out = []
        for x in v:
            out.extend(_strings_in(x))
        return out
    if isinstance(v, dict):
        out = []
        for x in v.values():
            out.extend(_strings_in(x))
        return out
    return []


def _safe_id(s):
    s = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(s)).strip("-")
    return s[:80] or "unknown-case"


def _looks_like_path(s):
    if not isinstance(s, str) or len(s) > 400 or "\n" in s:
        return False
    if "/" in s or "\\" in s:
        return True
    return os.path.splitext(s)[1].lower() in (DATA_EXTS | DB_EXTS | {".json", ".md", ".parquet"})


def _resolve_path(s, bases):
    cands = [s]
    if s.startswith("/input/"):
        cands.append(s[len("/input/"):])  # local simulation: /input/xxx -> xxx under input_dir
    for c in cands:
        if os.path.isabs(c) and os.path.exists(c):
            return os.path.abspath(c)
        for b in bases:
            cand = os.path.abspath(os.path.join(b, c))
            if os.path.exists(cand):
                return cand
    return None


def _extract_case_paths(case, bases):
    found = []
    if not isinstance(case, (dict, list)):
        return found
    for p, k, v in _walk(case):
        for s in _strings_in(v):
            if _looks_like_path(s):
                rp = _resolve_path(s.strip(), bases)
                if rp and rp not in found:
                    found.append(rp)
    return found


def sniff_delimiter(text):
    lines = [ln for ln in text.splitlines()[:20] if ln.strip()]
    if not lines:
        return ","
    best, best_score = ",", -1
    sample = lines[:10]
    for d in [",", "\t", ";", "|"]:
        counts = [ln.count(d) for ln in sample]
        c0 = counts[0]
        if c0 <= 0:
            continue
        consistent = sum(1 for c in counts if c == c0)
        score = c0 * 1000 + consistent
        if score > best_score:
            best, best_score = d, score
    return best


def _clean_columns(header):
    cols, seen = [], {}
    for i, c in enumerate(header):
        name = str(c).strip().strip('"').strip("'").strip()
        if not name:
            name = "col_%d" % (i + 1)
        if name in seen:
            seen[name] += 1
            name = "%s_%d" % (name, seen[name])
        else:
            seen[name] = 1
        cols.append(name)
    return cols


def parse_delimited(text, delimiter, max_rows=50000):
    """Parse CSV/TSV text -> (columns, rows[list[dict]], notes)."""
    notes = []
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw = [r for r in reader if any((c or "").strip() for c in r)]
    if not raw:
        return [], [], ["empty_file"]
    first = raw[0]
    num_like = sum(1 for c in first if to_float(c) is not None)
    has_header = num_like < max(1, len(first) // 2)
    if has_header:
        columns = _clean_columns(first)
        data_rows = raw[1:]
    else:
        columns = ["col_%d" % (i + 1) for i in range(len(first))]
        data_rows = raw
        notes.append("no_header_detected")
    if len(data_rows) > max_rows:
        notes.append("rows_truncated_to_%d" % max_rows)
        data_rows = data_rows[:max_rows]
    rows = []
    for r in data_rows:
        if len(r) < len(columns):
            r = list(r) + [""] * (len(columns) - len(r))
        d = {}
        for i, c in enumerate(columns):
            v = r[i] if i < len(r) else ""
            d[c] = v.strip() if isinstance(v, str) else v
        rows.append(d)
    return columns, rows, notes


def _matrix_to_table(matrix):
    """Convert a raw matrix (list of lists) into (columns, rows, notes) with header detection."""
    raw = [r for r in matrix if any((str(c) if c is not None else "").strip() for c in r)]
    if not raw:
        return [], [], ["empty_file"]
    first = ["" if c is None else str(c) for c in raw[0]]
    num_like = sum(1 for c in first if to_float(c) is not None)
    has_header = num_like < max(1, len(first) // 2)
    notes = []
    if has_header:
        columns = _clean_columns(first)
        data_rows = raw[1:]
    else:
        columns = ["col_%d" % (i + 1) for i in range(len(first))]
        data_rows = raw
        notes.append("no_header_detected")
    rows = []
    for r in data_rows:
        d = {}
        for i, c in enumerate(columns):
            v = r[i] if i < len(r) else ""
            if v is None:
                v = ""
            d[c] = v.strip() if isinstance(v, str) else v
        rows.append(d)
    return columns, rows, notes


def _read_xlsx_stdlib(path):
    """Pure-stdlib .xlsx reader (zip + XML): fallback when pandas/openpyxl/xlrd are unavailable."""
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        z = zipfile.ZipFile(path)
    except Exception as e:
        return None, None, "xlsx_zip_failed: %s" % e
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    try:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        sheets = sorted(n for n in z.namelist()
                        if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not sheets:
            return None, None, "xlsx_no_worksheet"
        root = ET.fromstring(z.read(sheets[0]))
        matrix = []
        for row in root.iter(ns + "row"):
            cells = {}
            for c in row.findall(ns + "c"):
                ref = c.get("r") or ""
                letters = "".join(ch for ch in ref if ch.isalpha())
                col_idx = 0
                for ch in letters:
                    col_idx = col_idx * 26 + (ord(ch.upper()) - 64)
                col_idx = max(0, col_idx - 1)
                t = c.get("t")
                v = c.find(ns + "v")
                if t == "s" and v is not None:
                    try:
                        val = shared[int(v.text)]
                    except Exception:
                        val = v.text
                elif t == "inlineStr":
                    is_el = c.find(ns + "is")
                    val = "".join(tt.text or "" for tt in is_el.iter(ns + "t")) if is_el is not None else ""
                else:
                    val = v.text if v is not None else ""
                cells[col_idx] = val
            if cells:
                width = max(cells.keys()) + 1
                matrix.append([cells.get(i, "") for i in range(width)])
        if not matrix:
            return None, None, "xlsx_empty"
        cols, rows, notes = _matrix_to_table(matrix)
        return cols, rows, None if not notes else ";".join(notes)
    except Exception as e:
        return None, None, "xlsx_stdlib_failed: %s" % e


def _read_excel(path):
    """Try pandas first; fall back to the stdlib xlsx reader (works without pandas/xlrd)."""
    err = None
    if HAS_PANDAS:
        try:
            df = pd.read_excel(path)
            df.columns = _clean_columns(list(df.columns))
            rows = df.where(pd.notnull(df), None).to_dict(orient="records")
            return list(df.columns), rows, None
        except Exception as e:
            err = "excel_read_failed: %s" % e
    cols, rows, err2 = _read_xlsx_stdlib(path)
    if cols is not None:
        return cols, rows, err2
    return None, None, err or err2 or "excel_read_failed"


def _read_json_table(path):
    data = read_json(path)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        cols = list(data[0].keys())
        return cols, [{c: r.get(c) for c in cols} for r in data if isinstance(r, dict)], None
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                cols = list(v[0].keys())
                return cols, [{c: r.get(c) for c in cols} for r in v if isinstance(r, dict)], None
    return None, None, "json_not_tabular"


def read_table_file(path):
    """Read one data file into (columns, rows, meta)."""
    ext = os.path.splitext(path)[1].lower()
    meta = {"path": path, "name": os.path.basename(path), "ext": ext, "encoding": None,
            "delimiter": None, "notes": [], "error": None}
    try:
        if ext in (".csv", ".tsv", ".txt", ".dat", ".data"):
            text, enc = read_text(path)
            meta["encoding"] = enc
            delim = "\t" if ext == ".tsv" else sniff_delimiter(text)
            meta["delimiter"] = delim
            cols, rows, notes = parse_delimited(text, delim)
            meta["notes"] = notes
            return cols, rows, meta
        if ext in (".xlsx", ".xls"):
            cols, rows, err = _read_excel(path)
            if cols is None:
                meta["error"] = err
                return None, None, meta
            if err:
                meta["notes"].append(err)
            return cols, rows, meta
        if ext == ".json":
            cols, rows, err = _read_json_table(path)
            if err:
                meta["error"] = err
                return None, None, meta
            return cols, rows, meta
        meta["error"] = "unsupported_ext"
        return None, None, meta
    except Exception as e:
        meta["error"] = "%s: %s" % (type(e).__name__, e)
        return None, None, meta


def infer_column_types(columns, rows):
    """Return {col: {"type": numeric|categorical|text|empty, "numeric_ratio": x, "unique": n}}."""
    out = {}
    n = len(rows)
    for c in columns:
        vals = [r.get(c) for r in rows]
        non_empty = [v for v in vals if v is not None and str(v).strip() != ""]
        if not non_empty:
            out[c] = {"type": "empty", "numeric_ratio": 0.0, "unique": 0}
            continue
        num = sum(1 for v in non_empty if to_float(v) is not None)
        ratio = num / float(len(non_empty))
        uniq = len({str(v) for v in non_empty})
        if ratio >= 0.8:
            t = "numeric"
        elif uniq <= 20 and uniq < max(2, len(non_empty)):
            t = "categorical"
        else:
            t = "text"
        out[c] = {"type": t, "numeric_ratio": round(ratio, 3), "unique": uniq, "n_non_empty": len(non_empty)}
    return out


def profile_table(path, columns, rows, meta=None):
    meta = meta or {}
    types = infer_column_types(columns, rows)
    missing = {}
    for c in columns:
        missing[c] = sum(1 for r in rows if r.get(c) is None or str(r.get(c)).strip() == "")
    head = [{c: r.get(c) for c in columns} for r in rows[:5]]
    num_summary = {}
    for c in columns:
        if types[c]["type"] != "numeric":
            continue
        vals = [to_float(r.get(c)) for r in rows]
        vals = [v for v in vals if v is not None]
        if vals:
            num_summary[c] = {"min": min(vals), "max": max(vals)}
    return {
        "path": path,
        "name": os.path.basename(path),
        "ext": os.path.splitext(path)[1].lower(),
        "n_rows": len(rows),
        "n_cols": len(columns),
        "columns": list(columns),
        "types": types,
        "missing": missing,
        "numeric_summary": num_summary,
        "head": head,
        "encoding": meta.get("encoding"),
        "delimiter": meta.get("delimiter"),
        "notes": meta.get("notes") or [],
        "error": meta.get("error"),
    }


def extract_data_dictionary(case):
    """Extract case-provided field descriptions into {col: {...}}."""
    out = {}
    if not isinstance(case, (dict, list)):
        return out
    for p, k, v in _collect(case, DICT_KEYS):
        items = []
        if isinstance(v, dict):
            # either {col: desc} or a single field descriptor
            if any(kk in v for kk in ("name", "column", "field")) and any(
                kk in v for kk in ("description", "desc", "meaning", "unit", "type", "dtype")
            ):
                items.append(v)
            else:
                for col, desc in v.items():
                    if isinstance(desc, str):
                        items.append({"name": col, "description": desc})
                    elif isinstance(desc, dict):
                        d = dict(desc)
                        d.setdefault("name", col)
                        items.append(d)
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, dict):
                    items.append(it)
                elif isinstance(it, str) and ":" in it:
                    a, b = it.split(":", 1)
                    items.append({"name": a.strip(), "description": b.strip()})
        for it in items:
            name = it.get("name") or it.get("column") or it.get("field") or it.get("key")
            if not name:
                continue
            name = str(name)
            entry = out.setdefault(name, {})
            for src, dst in (("description", "description"), ("desc", "description"),
                             ("meaning", "description"), ("unit", "unit"),
                             ("type", "declared_type"), ("dtype", "declared_type"),
                             ("role", "role"), ("note", "note"), ("notes", "note")):
                if it.get(src) and not entry.get(dst):
                    entry[dst] = truncate(it.get(src), 300)
    return out


def _guess_role(col, ctype):
    nk = norm_key(col)
    if any(h in nk for h in TARGET_HINTS):
        return "target_candidate"
    if any(h in nk for h in GROUP_HINTS):
        return "group_candidate"
    if ctype == "numeric":
        return "feature"
    return "categorical"


def build_data_dictionary(columns, rows, types, case_dict):
    """Merge case-provided descriptions with inferred column facts."""
    dd = {}
    for c in columns:
        vals = [r.get(c) for r in rows]
        non_empty = [str(v) for v in vals if v is not None and str(v).strip() != ""]
        entry = {
            "name": c,
            "dtype": types[c]["type"],
            "role": _guess_role(c, types[c]["type"]),
            "missing": sum(1 for v in vals if v is None or str(v).strip() == ""),
            "unique": types[c]["unique"],
            "sample_values": [truncate(v, 60) for v in non_empty[:3]],
            "source": "inferred",
        }
        if types[c]["type"] == "numeric":
            nums = [to_float(v) for v in non_empty]
            nums = [x for x in nums if x is not None]
            if nums:
                entry["min"] = min(nums)
                entry["max"] = max(nums)
        # case-provided descriptions (match by exact or normalized name)
        cd = case_dict.get(c)
        if cd is None:
            for k, v in case_dict.items():
                if norm_key(k) == norm_key(c):
                    cd = v
                    break
        if cd:
            for k2, v2 in cd.items():
                if k2 in ("name",):
                    continue
                entry[k2] = v2
            entry["source"] = "task+inferred"
        dd[c] = entry
    # case descriptions for columns that do not exist in data
    for k, v in case_dict.items():
        if k not in dd and not any(norm_key(k) == norm_key(c) for c in dd):
            dd[k] = {"name": k, "dtype": "unknown", "role": "unknown", "source": "task",
                     "note": "described_in_task_but_not_found_in_data", **v}
    return dd


def ingest(case_path, task_path, input_dir, work_dir):
    """Main entry: returns the full ingestion context."""
    errors, anomalies, warnings = [], [], []
    bases = [input_dir, os.path.dirname(os.path.abspath(case_path)) if case_path else input_dir]

    # ---- case.json -------------------------------------------------------
    case = None
    if case_path and os.path.exists(case_path):
        raw, enc = read_text(case_path)
        case = read_json(case_path)
        if case is None:
            errors.append({"stage": "ingest", "type": "case_json_parse_failed",
                           "detail": truncate(raw, 300)})
    else:
        errors.append({"stage": "ingest", "type": "case_json_missing",
                       "detail": str(case_path)})

    # ---- task text -------------------------------------------------------
    task_parts, task_sources = [], []
    if task_path and os.path.exists(task_path):
        t, _ = read_text(task_path)
        if t.strip():
            task_parts.append(t)
            task_sources.append(os.path.basename(task_path))
    if case is not None:
        for p, k, v in _collect(case, TASK_KEYS):
            for s in _strings_in(v):
                if s.strip() and s.strip() not in task_parts:
                    task_parts.append(s.strip())
                    task_sources.append(p)
    task_text = "\n\n".join(task_parts)[:30000]

    # ---- output_contract / evidence / constraints -------------------------
    contract_hits = _collect(case, CONTRACT_KEYS) if case is not None else []
    output_contract = None
    contract_source = None
    if contract_hits:
        contract_source, _, output_contract = contract_hits[0]
    evidence_hits = _collect(case, EVIDENCE_KEYS) if case is not None else []
    evidence_scope = evidence_hits[0][2] if evidence_hits else None
    constraint_hits = _collect(case, CONSTRAINT_KEYS) if case is not None else []
    constraints = [{"path": p, "value": v} for p, _, v in constraint_hits[:10]]

    # ---- case_id ---------------------------------------------------------
    case_id = None
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "caseID", "id", "name", "case", "case_name"):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                case_id = str(v).strip()
                break
    if not case_id and case_path:
        case_id = os.path.splitext(os.path.basename(case_path))[0]
    if not case_id:
        case_id = "unknown-case"
    case_id = _safe_id(case_id)

    # ---- files on disk -----------------------------------------------------
    disk_files = [os.path.abspath(p) for p in list_files(input_dir)]
    extra_paths = [os.path.abspath(p) for p in (_extract_case_paths(case, bases) if case is not None else [])]
    all_paths = list(dict.fromkeys(disk_files + extra_paths))
    files = []
    for p in all_paths:
        try:
            st = os.stat(p)
            files.append({"path": p, "name": os.path.basename(p),
                          "ext": os.path.splitext(p)[1].lower(), "size": st.st_size,
                          "sha256": sha256_file(p)})
        except OSError as e:
            warnings.append({"type": "file_stat_failed", "detail": "%s: %s" % (p, e)})

    # ---- tables (csv/tsv/txt/xlsx/json) ------------------------------------
    tables = []
    loaded = []  # (path, columns, rows, meta)
    for f in files:
        if f["ext"] in DATA_EXTS and f["ext"] != ".json":
            cols, rows, meta = read_table_file(f["path"])
            if meta.get("error") or cols is None:
                anomalies.append({"type": "table_read_failed", "file": f["name"],
                                  "detail": meta.get("error")})
                continue
            prof = profile_table(f["path"], cols, rows, meta)
            tables.append(prof)
            loaded.append((f["path"], cols, rows, meta))
            if meta.get("notes"):
                anomalies.append({"type": "table_parse_notes", "file": f["name"],
                                  "detail": meta["notes"]})

    # ---- sqlite databases ---------------------------------------------------
    db_profiles = []
    db_paths = [f["path"] for f in files if f["ext"] in DB_EXTS]
    for p in db_paths:
        prof = sqlite_probe.probe_db(p)
        db_profiles.append(prof)
        if prof.get("error"):
            anomalies.append({"type": "db_probe_error", "file": os.path.basename(p),
                              "detail": prof["error"]})
    # sqlite file might carry other extensions (e.g. .sqlite / no ext): sniff header
    for f in files:
        if f["ext"] not in DB_EXTS and f["ext"] not in DATA_EXTS and f["size"] > 100:
            try:
                with open(f["path"], "rb") as fh:
                    head = fh.read(16)
                if head.startswith(b"SQLite format 3"):
                    prof = sqlite_probe.probe_db(f["path"])
                    db_profiles.append(prof)
            except OSError:
                pass

    # ---- choose main table ---------------------------------------------------
    main = None
    explicit = [p for p in extra_paths if os.path.splitext(p)[1].lower() in DATA_EXTS]
    for p in explicit:
        for (tp, cols, rows, meta) in loaded:
            if tp == p:
                main = {"path": tp, "name": os.path.basename(tp), "kind": "file",
                        "columns": cols, "rows": rows, "meta": meta}
                break
        if main:
            break
    if main is None and loaded:
        # largest table by rows
        best = max(loaded, key=lambda x: len(x[2]))
        main = {"path": best[0], "name": os.path.basename(best[0]), "kind": "file",
                "columns": best[1], "rows": best[2], "meta": best[3]}
    if main is None:
        # fall back to largest sqlite table
        best_db = None
        for prof in db_profiles:
            if not prof.get("ok"):
                continue
            for t in prof.get("tables", []):
                if t.get("error") or not t.get("rows"):
                    continue
                if best_db is None or t["rows"] > best_db[2]:
                    best_db = (prof["path"], t["name"], t["rows"])
        if best_db:
            try:
                cols, raw_rows = sqlite_probe.read_table_rows(best_db[0], best_db[1])
                rows = [dict(zip(cols, r)) for r in raw_rows]
                main = {"path": "%s#%s" % (best_db[0], best_db[1]), "name": best_db[1],
                        "kind": "sqlite_table", "columns": cols, "rows": rows, "meta": {}}
            except Exception as e:
                anomalies.append({"type": "db_table_read_failed", "detail": str(e)})

    if main is None:
        anomalies.append({"type": "no_tabular_data_found",
                          "detail": "no csv/tsv/xlsx/sqlite table could be loaded"})

    # ---- data dictionary -------------------------------------------------------
    case_dict = extract_data_dictionary(case) if case is not None else {}
    if main is not None:
        types = infer_column_types(main["columns"], main["rows"])
        dd = build_data_dictionary(main["columns"], main["rows"], types, case_dict)
    else:
        types, dd = {}, {}

    # ---- task profile (to be written by the pipeline) -------------------------
    profile = {
        "case_id": case_id,
        "case_path": case_path,
        "task_path": task_path,
        "input_dir": input_dir,
        "task_text": task_text,
        "task_sources": task_sources,
        "task_excerpt": truncate(task_text, 600),
        "output_contract": output_contract,
        "output_contract_source": contract_source,
        "evidence_scope": evidence_scope,
        "constraints": constraints,
        "files": files,
        "tables": tables,
        "databases": db_profiles,
        "main_table": None if main is None else {
            "path": main["path"], "name": main["name"], "kind": main["kind"],
            "n_rows": len(main["rows"]), "n_cols": len(main["columns"]),
            "columns": main["columns"], "types": types,
        },
        "data_dictionary": dd,
        "anomalies": anomalies,
        "errors": errors,
        "warnings": warnings,
    }
    ctx = {
        "profile": profile,
        "main": main,
        "types": types,
        "data_dictionary": dd,
        "output_contract": output_contract,
        "evidence_scope": evidence_scope,
        "task_text": task_text,
        "case_id": case_id,
        "case": case,
        "db_profiles": db_profiles,
        "errors": errors,
        "anomalies": anomalies,
    }
    return ctx


def extract_questions(task_text):
    """Extract explicit questions / numbered requirements from the task text (best-effort)."""
    qs, seen = [], set()
    if not task_text:
        return qs
    for line in task_text.splitlines():
        raw = line.strip()
        if not raw or len(raw) > 400:
            continue
        s = re.sub(r"^\s*(?:[-*•]|\d+[\.\)、]|[Qq]\d+[:：])\s*", "", raw).strip()
        is_q = s.endswith("?") or s.endswith("？")
        numbered = bool(re.match(r"^\s*(?:\d+[\.\)、]|[Qq]\d+[:：])\s*\S", raw))
        if (is_q or numbered) and 6 <= len(s) <= 300:
            key = s.lower()
            if key not in seen:
                seen.add(key)
                qs.append(s)
    return qs[:8]
