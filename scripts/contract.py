"""contract.py — parse output_contract (dict / list / str) and satisfy it in result.json.

The runtime contract says: "result.json with all original output_contract fields
and case_id". Since the contract shape is not known in advance, this module
extracts candidate field names recursively, echoes the raw contract, fills each
required field from the standard result payload when possible, and records any
gap explicitly (null + reason) instead of silently omitting it.
"""
from __future__ import annotations

import re

from pipeline_lib import truncate, norm_key

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,59}$")

# keys that are JSON-schema / contract plumbing rather than result fields
NOISE = {
    "type", "description", "desc", "items", "properties", "required", "enum", "title",
    "additionalproperties", "default", "examples", "example", "schema", "$schema",
    "fields", "required_fields", "columns", "format", "minimum", "maximum", "minlength",
    "maxlength", "pattern", "nullable", "anyof", "oneof", "allof", "ref", "$ref",
    "name", "field", "key", "id", "value", "values", "notes", "note",
}


def _fields_from_obj(obj, out, depth=0):
    if depth > 6:
        return
    if isinstance(obj, dict):
        for k in ("fields", "required_fields", "properties", "required", "columns", "outputs"):
            if k in obj and isinstance(obj[k], (list, dict)):
                _fields_from_obj(obj[k], out, depth + 1)
        for k, v in obj.items():
            kk = str(k)
            if kk.lower() in NOISE:
                continue
            if IDENT_RE.match(kk):
                out.append({"name": kk, "type_hint": type(v).__name__,
                            "description": truncate(v, 160) if isinstance(v, str) else None})
            if isinstance(v, (dict, list)):
                _fields_from_obj(v, out, depth + 1)
    elif isinstance(obj, list):
        for it in obj:
            if isinstance(it, str) and IDENT_RE.match(it.strip()):
                out.append({"name": it.strip(), "type_hint": None, "description": None})
            elif isinstance(it, dict):
                nm = it.get("name") or it.get("field") or it.get("key") or it.get("id") or it.get("column")
                if nm and IDENT_RE.match(str(nm)):
                    out.append({"name": str(nm), "type_hint": it.get("type"),
                                "description": truncate(it.get("description") or it.get("desc") or "", 160) or None})
                else:
                    _fields_from_obj(it, out, depth + 1)
            elif isinstance(it, (list, dict)):
                _fields_from_obj(it, out, depth + 1)
    elif isinstance(obj, str):
        # natural-language contract: prefer the part after the first colon,
        # e.g. "result.json must include: summary, findings, stats, figures"
        stop = {"include", "includes", "must", "should", "contain", "contains", "have", "has",
                "following", "fields", "field", "keys", "key", "result", "json", "output",
                "outputs", "with", "and", "the", "all", "required", "ensure", "make", "sure"}
        text = obj
        if ":" in obj:
            tail = obj.split(":", 1)[1]
            for tok in re.split(r"[,;，、\s]+", tail):
                tok = tok.strip().strip("`\"'.").strip()
                if IDENT_RE.match(tok) and tok.lower() not in NOISE and tok.lower() not in stop:
                    out.append({"name": tok, "type_hint": None, "description": None})
        for m in re.finditer(r"[`\"']([A-Za-z_][A-Za-z0-9_]{1,59})[`\"']", text):
            out.append({"name": m.group(1), "type_hint": None, "description": None})
        for m in re.finditer(r"\b([a-z_][a-z0-9_]{2,40})\s*(?::|\()", text):
            nm = m.group(1)
            if nm.lower() not in stop and nm.lower() not in NOISE:
                out.append({"name": nm, "type_hint": None, "description": None})


def parse_contract(raw, task_text=""):
    """Return {"found", "raw", "fields": [{name,type_hint,description}], "notes"}."""
    fields, notes = [], []
    if raw is not None:
        _fields_from_obj(raw, fields, 0)
    if not fields and task_text:
        # fall back to identifiers quoted near "result.json" in the task text
        for m in re.finditer(r"result\.json[^\n]{0,200}", task_text or ""):
            for mm in re.finditer(r"[`\"']([A-Za-z_][A-Za-z0-9_]{1,59})[`\"']", m.group(0)):
                fields.append({"name": mm.group(1), "type_hint": None, "description": None})
        if fields:
            notes.append("fields inferred from task text near 'result.json'")
    # dedupe + drop noise + drop names that are obviously not result fields
    seen, uniq = set(), []
    for f in fields:
        n = f["name"]
        if n.lower() in NOISE or n in seen:
            continue
        seen.add(n)
        uniq.append(f)
    return {"found": raw is not None, "raw": raw, "fields": uniq, "notes": notes}


# semantic mapping: contract field name -> getter on the standard result
SEMANTIC = {
    "summary": lambda r: r.get("summary"),
    "abstract": lambda r: r.get("summary"),
    "overview": lambda r: r.get("summary"),
    "conclusion": lambda r: r.get("summary"),
    "conclusions": lambda r: r.get("summary"),
    "answer": lambda r: r.get("summary"),
    "findings": lambda r: r.get("findings"),
    "insights": lambda r: r.get("findings"),
    "key_findings": lambda r: r.get("findings"),
    "key_results": lambda r: r.get("findings"),
    "results": lambda r: r.get("findings"),
    "analysis": lambda r: r.get("findings"),
    "figures": lambda r: r.get("figures"),
    "charts": lambda r: r.get("figures"),
    "plots": lambda r: r.get("figures"),
    "visualizations": lambda r: r.get("figures"),
    "tables": lambda r: r.get("tables"),
    "data": lambda r: r.get("tables"),
    "datasets": lambda r: r.get("sources"),
    "checks": lambda r: r.get("checks"),
    "quality": lambda r: r.get("checks"),
    "quality_checks": lambda r: r.get("checks"),
    "qa": lambda r: r.get("checks"),
    "anomalies": lambda r: r.get("anomalies"),
    "issues": lambda r: r.get("anomalies"),
    "errors": lambda r: r.get("anomalies"),
    "uncertainties": lambda r: r.get("uncertainties"),
    "uncertainty": lambda r: r.get("uncertainties"),
    "limitations": lambda r: r.get("limits"),
    "limits": lambda r: r.get("limits"),
    "sources": lambda r: r.get("sources"),
    "inputs": lambda r: r.get("sources"),
    "evidence": lambda r: r.get("evidence_index"),
    "evidence_index": lambda r: r.get("evidence_index"),
    "evidence_scope": lambda r: r.get("evidence_index"),
    "stats": lambda r: r.get("stats"),
    "statistics": lambda r: r.get("stats"),
    "tests": lambda r: r.get("stats", {}).get("tests") if isinstance(r.get("stats"), dict) else None,
    "sql": lambda r: r.get("sql"),
    "queries": lambda r: r.get("sql", {}).get("queries") if isinstance(r.get("sql"), dict) else None,
    "database": lambda r: r.get("sql"),
    "db": lambda r: r.get("sql"),
    "cleaning": lambda r: r.get("cleaning"),
    "cleaned_data": lambda r: r.get("tables"),
    "clean_table": lambda r: r.get("tables", {}).get("clean_table") if isinstance(r.get("tables"), dict) else None,
    "report": lambda r: r.get("report"),
    "report_path": lambda r: r.get("report"),
    "report_md": lambda r: r.get("report"),
    "status": lambda r: r.get("status"),
    "case_id": lambda r: r.get("case_id"),
    "manifest": lambda r: r.get("manifest"),
    "data_dictionary": lambda r: r.get("data_dictionary"),
    "dictionary": lambda r: r.get("data_dictionary"),
    "method": lambda r: r.get("method_rationale"),
    "methods": lambda r: r.get("method_rationale"),
    "methodology": lambda r: r.get("method_rationale"),
    "method_rationale": lambda r: r.get("method_rationale"),
    "recompute": lambda r: r.get("recompute"),
    "validation": lambda r: r.get("recompute"),
    "notes": lambda r: r.get("limits"),
    "output_contract": lambda r: r.get("output_contract_echo"),
}


# fuzzy rules: if a contract field name contains one of the keywords, map to a standard getter
FUZZY = [
    (("summary", "abstract", "overview", "tldr", "brief"), "summary"),
    (("finding", "insight", "conclusion", "takeaway", "key_result", "answer", "result"), "findings"),
    (("fig", "chart", "plot", "visual"), "figures"),
    (("clean", "table", "data_preview"), "tables"),
    (("check", "qa", "quality", "valid"), "checks"),
    (("anomal", "issue", "error", "problem"), "anomalies"),
    (("uncertain", "limitation", "limit", "caveat"), "uncertainties"),
    (("stat", "test", "hypothes", "regress", "correl"), "stats"),
    (("sql", "query", "database", "db", "schema"), "sql"),
    (("dict", "field", "column"), "data_dictionary"),
    (("source", "input", "file"), "sources"),
    (("evidence",), "evidence_index"),
    (("method", "protocol", "rationale"), "method_rationale"),
    (("recomput", "reproduc", "verif"), "recompute"),
    (("report",), "report"),
    (("manifest",), "manifest"),
]


def _fuzzy_lookup(nk):
    for kws, target in FUZZY:
        for kw in kws:
            if kw in nk:
                getter = SEMANTIC.get(target)
                if getter is not None:
                    return getter, target
    return None, None


def fill_contract_fields(result, contract):
    """Ensure every contract field exists at the top level of result.

    Returns the list of gaps: [{"field", "reason"}].
    """
    gaps = []
    for f in contract.get("fields", []):
        name = f["name"]
        if name in result and result[name] is not None:
            continue
        if name in result and result[name] is None:
            gaps.append({"field": name, "reason": "present_but_null"})
            continue
        nk = norm_key(name)
        getter = SEMANTIC.get(nk)
        if getter is None:
            getter, _ = _fuzzy_lookup(nk)
        val = None
        if getter is not None:
            try:
                val = getter(result)
            except Exception:
                val = None
        if val is not None:
            result[name] = val
        else:
            result[name] = None
            gaps.append({"field": name, "reason": "not_computed: no semantic mapping for this field"})
    return gaps


def check_contract(result, contract):
    required = [f["name"] for f in contract.get("fields", [])]
    present = [n for n in required if n in result]
    missing = [n for n in required if n not in result]
    nulls = [n for n in required if n in result and result[n] is None]
    return {
        "satisfied": len(missing) == 0,
        "complete": len(missing) == 0 and len(nulls) == 0,
        "required": required,
        "present": present,
        "missing": missing,
        "null_fields": nulls,
    }
