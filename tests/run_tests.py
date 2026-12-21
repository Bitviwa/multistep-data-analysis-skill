#!/usr/bin/env python3
"""run_tests.py — local self-tests for the weekly-skill pipeline.

All fixtures are small synthetic tables generated at runtime in a temp directory
(no official case data, no prepared answers). Covers:
  * regression-like, group-comparison-like and SQLite-like happy paths
  * contract shapes: dict / list / string
  * failure modes: empty table, GBK encoding, constant column, type mismatch,
    broken sqlite file, missing case.json

Run:  python3 tests/run_tests.py
"""
from __future__ import annotations

import csv
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUN = os.path.join(ROOT, "scripts", "run_pipeline.py")


def _csv(path, header, rows, encoding="utf-8"):
    with open(path, "w", encoding=encoding, newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _run(tmp, name, case, files, task="分析数据并给出报告。"):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    if case is not None:
        with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as f:
            json.dump(case, f, ensure_ascii=False)
    for fn, content in files.items():
        p = os.path.join(d, fn)
        if isinstance(content, bytes):
            open(p, "wb").write(content)
        elif isinstance(content, str):
            open(p, "w", encoding="utf-8").write(content)
    if task is not None:
        open(os.path.join(d, "task.md"), "w", encoding="utf-8").write(task)
    out = os.path.join(d, "out")
    wk = os.path.join(d, "wk")
    proc = subprocess.run(
        [sys.executable, RUN, "--case", os.path.join(d, "case.json"),
         "--task", os.path.join(d, "task.md"), "--out", out, "--work", wk, "--input-dir", d],
        capture_output=True, text=True, timeout=300,
    )
    res = None
    rp = os.path.join(out, "result.json")
    if os.path.exists(rp):
        with open(rp, encoding="utf-8") as f:
            res = json.load(f)
    return proc, res, out


def _ok(cond, msg):
    return (bool(cond), msg)


def main():
    random.seed(11)
    tmp = tempfile.mkdtemp(prefix="weekly_skill_tests_")
    results = []
    try:
        # ---- t1: regression-like + dict contract ---------------------------
        rows = []
        for i in range(80):
            x1, x2, x3 = random.gauss(0, 1), random.gauss(0, 1), random.gauss(0, 1)
            y = 2 + 0.5 * x1 - 0.3 * x2 + 0.8 * x3 + random.gauss(0, 0.4)
            rows.append([round(x1, 3), round(x2, 3), round(x3, 3), round(y, 3)])
        rows[3] = list(rows[2])
        rows[5][0] = ""
        rows[6][1] = "bad"
        case = {"case_id": "t1", "task": "回归分析 y 与 x1 x2 x3",
                "data": {"path": "data.csv"},
                "data_dictionary": {"y": {"description": "目标", "role": "target"}},
                "output_contract": {"summary": "s", "findings": "l", "figures": "l", "checks": "l", "report": "p"}}
        os.makedirs(os.path.join(tmp, "t1"), exist_ok=True)
        _csv(os.path.join(tmp, "t1", "data.csv"), ["x1", "x2", "x3", "y"], rows)
        p, res, out = _run(tmp, "t1", case, {})
        results.append(_ok(p.returncode == 0 and res and res["status"] == "success", "t1 regression success"))
        results.append(_ok(res and res.get("contract_check", {}).get("complete"), "t1 contract complete"))
        results.append(_ok(res and res.get("recompute", {}).get("passed"), "t1 recompute passed"))
        results.append(_ok(res and (res.get("stats", {}).get("regression") or {}).get("r2", 0) > 0.5, "t1 regression r2 > 0.5"))
        results.append(_ok(res and any(c.get("checkpoint") == "chart_selection" for c in res.get("checks", [])), "t1 chart check present"))
        results.append(_ok(res and any(a.get("type") == "duplicates_removed" for a in res.get("anomalies", [])), "t1 duplicate anomaly recorded"))
        results.append(_ok(res and any(a.get("type") == "type_mismatch" for a in res.get("anomalies", [])), "t1 type mismatch recorded"))

        # ---- t2: group comparison + list contract ---------------------------
        rows = []
        for g, mu in (("A", 0.0), ("B", 1.5), ("C", 3.0)):
            for i in range(25):
                rows.append([round(random.gauss(mu, 1), 3), round(random.gauss(0, 1), 3), g])
        case = {"id": "t2", "instructions": {"text": "比较三组差异"},
                "output_contract": [{"name": "summary"}, {"name": "key_findings"}, {"name": "tables"}, {"name": "figures"}]}
        os.makedirs(os.path.join(tmp, "t2"), exist_ok=True)
        _csv(os.path.join(tmp, "t2", "data.csv"), ["v1", "v2", "group"], rows)
        p, res, out = _run(tmp, "t2", case, {})
        results.append(_ok(p.returncode == 0 and res and res["status"] == "success", "t2 group success"))
        results.append(_ok(res and len(res.get("stats", {}).get("tests", [])) >= 2, "t2 tests executed"))
        results.append(_ok(res and res.get("contract_check", {}).get("complete"), "t2 list contract complete"))
        results.append(_ok(res and any(t.get("p_adj") is not None for t in res.get("stats", {}).get("tests", [])), "t2 p_adj present"))

        # ---- t3: sqlite + string contract ------------------------------------
        d = os.path.join(tmp, "t3")
        os.makedirs(d, exist_ok=True)
        db = os.path.join(d, "d.db")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE items (id INTEGER, grp TEXT, val REAL)")
        con.executemany("INSERT INTO items VALUES (?,?,?)",
                        [(i, "g%d" % (i % 2), random.gauss(i % 2 * 2, 1)) for i in range(40)])
        con.commit()
        con.close()
        case = {"case_id": "t3", "question": "查询 items 表",
                "output_contract": "result.json must include: summary, findings, sql, checks, report"}
        p, res, out = _run(tmp, "t3", case, {},
                           task="查询每个 grp 的 val 均值\n```sql\nSELECT grp, AVG(val) AS m FROM items GROUP BY grp\n```")
        results.append(_ok(p.returncode == 0 and res and res["status"] in ("success", "partial"), "t3 sqlite runs"))
        results.append(_ok(res and len(res.get("sql", {}).get("databases", [])) == 1, "t3 db probed"))
        results.append(_ok(res and any(q.get("purpose") == "task_sql" and not q.get("error") for q in res.get("sql", {}).get("queries", [])), "t3 task sql executed"))
        results.append(_ok(res and res.get("contract_check", {}).get("complete"), "t3 string contract complete"))

        # ---- t4: empty table --------------------------------------------------
        case = {"case_id": "t4", "task": "空表测试"}
        p, res, out = _run(tmp, "t4", case, {"data.csv": "a,b,c\n"})
        results.append(_ok(p.returncode in (0, 1) and res is not None, "t4 empty table does not crash"))
        results.append(_ok(res and res.get("status") in ("failed", "partial"), "t4 empty table status not success"))

        # ---- t5: GBK encoding ---------------------------------------------------
        rows = [[round(random.gauss(0, 1), 2), round(random.gauss(0, 1), 2)] for _ in range(30)]
        d = os.path.join(tmp, "t5")
        os.makedirs(d, exist_ok=True)
        _csv(os.path.join(d, "data.csv"), ["长度", "宽度"], rows, encoding="gbk")
        case = {"case_id": "t5", "task": "编码测试"}
        p, res, out = _run(tmp, "t5", case, {})
        results.append(_ok(p.returncode == 0 and res and res["status"] == "success", "t5 GBK csv parsed"))
        results.append(_ok(res and "长度" in (res.get("tables", {}).get("clean_table", {}).get("columns") or []), "t5 chinese columns preserved"))

        # ---- t6: constant column / zero variance -------------------------------
        rows = [[1.0, round(random.gauss(0, 1), 2)] for _ in range(30)]
        d = os.path.join(tmp, "t6")
        os.makedirs(d, exist_ok=True)
        _csv(os.path.join(d, "data.csv"), ["const", "v"], rows)
        case = {"case_id": "t6", "task": "常量列测试"}
        p, res, out = _run(tmp, "t6", case, {})
        results.append(_ok(p.returncode == 0 and res is not None, "t6 constant column no crash"))
        results.append(_ok(res and any(a.get("type") == "constant_columns" for a in res.get("anomalies", [])), "t6 constant column recorded"))

        # ---- t7: broken sqlite file ----------------------------------------------
        case = {"case_id": "t7", "task": "坏数据库测试"}
        p, res, out = _run(tmp, "t7", case, {"broken.db": b"this is not a sqlite database at all"})
        results.append(_ok(p.returncode in (0, 1) and res is not None, "t7 broken sqlite no crash"))
        results.append(_ok(res and any(a.get("type") in ("db_probe_error", "sqlite_failed") for a in res.get("anomalies", [])), "t7 broken sqlite recorded"))

        # ---- t8: missing case.json --------------------------------------------------
        d = os.path.join(tmp, "t8")
        os.makedirs(d, exist_ok=True)
        _csv(os.path.join(d, "data.csv"), ["a", "b"], [[1, 2], [3, 4], [5, 6], [7, 8]])
        p = subprocess.run([sys.executable, RUN, "--case", os.path.join(d, "case.json"),
                            "--task", os.path.join(d, "task.md"), "--out", os.path.join(d, "out"),
                            "--work", os.path.join(d, "wk"), "--input-dir", d],
                           capture_output=True, text=True, timeout=300)
        rp = os.path.join(d, "out", "result.json")
        res = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else None
        results.append(_ok(res is not None, "t8 missing case.json still writes result.json"))
        results.append(_ok(res and res.get("status") in ("partial", "failed"), "t8 missing case.json status honest"))

        # ---- t10: xlsx stdlib fallback (minimal xlsx built with zipfile) ----------------
        import zipfile
        d10 = os.path.join(tmp, "t10")
        os.makedirs(d10, exist_ok=True)
        sheet = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        sheet.append('<row r="1"><c r="A1" t="inlineStr"><is><t>x1</t></is></c>'
                     '<c r="B1" t="inlineStr"><is><t>y</t></is></c></row>')
        for i in range(2, 22):
            sheet.append('<row r="%d"><c r="A%d"><v>%d.5</v></c><c r="B%d"><v>%d.25</v></c></row>'
                         % (i, i, i, i, i * 2))
        sheet.append('</sheetData></worksheet>')
        with zipfile.ZipFile(os.path.join(d10, "data.xlsx"), "w") as z:
            z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
            z.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets></workbook>')
            z.writestr("xl/worksheets/sheet1.xml", "".join(sheet))
        case = {"case_id": "t10", "task": "xlsx fallback test", "output_contract": {"summary": "s"}}
        p, res, out = _run(tmp, "t10", case, {})
        results.append(_ok(p.returncode == 0 and res and res.get("status") == "success", "t10 xlsx stdlib fallback parsed"))
        results.append(_ok(res and "x1" in (res.get("tables", {}).get("clean_table", {}).get("columns") or []), "t10 xlsx columns preserved"))

        # ---- t11: fuzzy contract mapping ---------------------------------------------
        case = {"case_id": "t11", "task": "fuzzy contract test",
                "output_contract": {"key_insights": "list", "charts": "list", "quality_checks": "list", "db_summary": "obj"}}
        rows = [[round(random.gauss(0, 1), 2), round(random.gauss(0, 1), 2)] for _ in range(24)]
        os.makedirs(os.path.join(tmp, "t11"), exist_ok=True)
        _csv(os.path.join(tmp, "t11", "data.csv"), ["a", "b"], rows)
        p, res, out = _run(tmp, "t11", case, {})
        results.append(_ok(p.returncode == 0 and res is not None, "t11 fuzzy contract runs"))
        results.append(_ok(res and res.get("key_insights") is not None and res.get("charts") is not None
                           and res.get("quality_checks") is not None, "t11 fuzzy fields filled"))
        results.append(_ok(res and (res.get("contract_check") or {}).get("satisfied") is True, "t11 fuzzy contract satisfied"))

        # ---- t9: volume / file count -----------------------------------------------
        vol = res.get("artifact_volume") or {}
        results.append(_ok(vol.get("within_limits") is True, "t9 artifact volume within limits"))

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for ok, _ in results if ok)
    for ok, msg in results:
        print(("PASS " if ok else "FAIL ") + msg)
    print("\n%d/%d checks passed" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
