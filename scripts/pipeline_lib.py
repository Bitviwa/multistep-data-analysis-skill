"""pipeline_lib.py — shared helpers for the weekly-skill data-analysis pipeline.

Stdlib-first: the pipeline must run even when third-party scientific packages
are missing. Optional imports (numpy / scipy / matplotlib / sklearn / pandas)
are probed at runtime and degrade gracefully.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import sys
import time
import traceback

SKILL_NAME = "weekly-skill"
SKILL_VERSION = "1.1.0"

# ---------------------------------------------------------------------------
# Optional dependencies (probed once)
# ---------------------------------------------------------------------------
def _try_import(name):
    try:
        import importlib
        return importlib.import_module(name)
    except Exception:
        return None

np = _try_import("numpy")
pd = _try_import("pandas")
sps = _try_import("scipy.stats")
mpl = _try_import("matplotlib")
sklearn = _try_import("sklearn")

HAS_NUMPY = np is not None
HAS_PANDAS = pd is not None
HAS_SCIPY = sps is not None
HAS_MPL = mpl is not None
HAS_SKLEARN = sklearn is not None


def env_probe():
    """Return a compact, JSON-safe description of the runtime environment."""
    info = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "packages": {
            "numpy": getattr(np, "__version__", None) if HAS_NUMPY else None,
            "pandas": getattr(pd, "__version__", None) if HAS_PANDAS else None,
            "scipy": None,
            "matplotlib": getattr(mpl, "__version__", None) if HAS_MPL else None,
            "sklearn": getattr(sklearn, "__version__", None) if HAS_SKLEARN else None,
        },
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
    }
    if HAS_SCIPY:
        try:
            import scipy
            info["packages"]["scipy"] = getattr(scipy, "__version__", None)
        except Exception:
            pass
    return info


# ---------------------------------------------------------------------------
# JSON / text IO
# ---------------------------------------------------------------------------
def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def sanitize(o):
    """Convert numpy / non-finite values into plain JSON-safe Python objects."""
    if o is None or isinstance(o, (bool, str)):
        return o
    if isinstance(o, int):
        return o
    if isinstance(o, float):
        if math.isnan(o) or math.isinf(o):
            return None
        return o
    if isinstance(o, dict):
        return {str(k): sanitize(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [sanitize(v) for v in o]
    # numpy scalars / arrays
    if hasattr(o, "tolist"):
        try:
            return sanitize(o.tolist())
        except Exception:
            pass
    if hasattr(o, "item"):
        try:
            return sanitize(o.item())
        except Exception:
            pass
    return str(o)


def write_json(path, obj, indent=1):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sanitize(obj), f, ensure_ascii=False, indent=indent, default=str)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def read_text(path, limit=None):
    """Read a text file trying several encodings; return (text, encoding_used)."""
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"]
    for enc in encodings:
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                data = f.read() if limit is None else f.read(limit)
            return data, enc
        except (UnicodeDecodeError, UnicodeError):
            continue
        except Exception:
            break
    # last resort: binary decode with replacement
    try:
        with open(path, "rb") as f:
            raw = f.read() if limit is None else f.read(limit)
        return raw.decode("utf-8", errors="replace"), "utf-8-replace"
    except Exception:
        return "", "unreadable"


def truncate(s, n=240):
    s = "" if s is None else str(s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    return s[: n - 1] + "…"


def norm_key(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_info(path, base=None):
    """Compact file record with hash/size (relative path when base given)."""
    try:
        st = os.stat(path)
        rel = os.path.relpath(path, base).replace("\\", "/") if base else path
        return {"path": rel, "size": st.st_size, "sha256": sha256_file(path)}
    except Exception as e:
        return {"path": path, "error": str(e)}


def list_files(root, skip_dirs=None):
    skip_dirs = set(skip_dirs or [".git", "__pycache__", ".venv", "venv", "node_modules"])
    out = []
    if not root or not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in skip_dirs and not d.startswith(".")]
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            out.append(os.path.join(dirpath, fn))
    return out


# ---------------------------------------------------------------------------
# numbers
# ---------------------------------------------------------------------------
def is_num(v):
    if v is None or isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))
    return False


def to_float(v):
    """Best-effort numeric conversion; returns None when not numeric."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    s = str(v).strip().replace(",", "")
    if s == "":
        return None
    try:
        f = float(s)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return None


def fmt_num(x, nd=4):
    if x is None:
        return "NA"
    try:
        f = float(x)
    except Exception:
        return str(x)
    if math.isnan(f) or math.isinf(f):
        return "NA"
    if abs(f) >= 1e5 or (abs(f) > 0 and abs(f) < 1e-3):
        return f"{f:.{nd}e}"
    return f"{f:.{nd}f}".rstrip("0").rstrip(".")


def pct(a, b):
    if not b:
        return 0.0
    return round(100.0 * a / b, 2)


def mean(xs):
    xs = [x for x in xs if is_num(x)]
    return sum(xs) / len(xs) if xs else None


def median(xs):
    xs = sorted(x for x in xs if is_num(x))
    n = len(xs)
    if n == 0:
        return None
    if n % 2 == 1:
        return xs[n // 2]
    return (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def quantile(xs, q):
    """Linear-interpolation quantile (numpy 'linear' method)."""
    xs = sorted(x for x in xs if is_num(x))
    n = len(xs)
    if n == 0:
        return None
    if n == 1:
        return xs[0]
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def stdev(xs, ddof=1):
    xs = [x for x in xs if is_num(x)]
    n = len(xs)
    if n <= ddof:
        return None
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - ddof)
    return math.sqrt(var)


def skewness(xs):
    xs = [x for x in xs if is_num(x)]
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    if sd == 0:
        return 0.0
    return sum(((x - m) / sd) ** 3 for x in xs) / n


def kurtosis(xs):
    """Excess kurtosis (Fisher)."""
    xs = [x for x in xs if is_num(x)]
    n = len(xs)
    if n < 4:
        return None
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    if sd == 0:
        return 0.0
    return sum(((x - m) / sd) ** 4 for x in xs) / n - 3.0


def pearson(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if is_num(a) and is_num(b)]
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(a for a, _ in pairs) / n
    my = sum(b for _, b in pairs) / n
    sxx = sum((a - mx) ** 2 for a, _ in pairs)
    syy = sum((b - my) ** 2 for _, b in pairs)
    if sxx == 0 or syy == 0:
        return None
    sxy = sum((a - mx) * (b - my) for a, b in pairs)
    return max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))


def rankdata(xs):
    """Average ranks (1-based) with ties handled."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if is_num(a) and is_num(b)]
    if len(pairs) < 3:
        return None
    return pearson(rankdata([a for a, _ in pairs]), rankdata([b for _, b in pairs]))


def ols_fit(X, y):
    """Ordinary least squares with intercept via normal equations.

    X: list of rows (each row list of floats, no intercept column), y: list.
    Returns dict(beta, r2, adj_r2, n, p, resid_sd, se, tvals) or None.
    """
    n = len(y)
    if n < 3 or not X or len(X[0]) == 0:
        return None
    k = len(X[0]) + 1  # incl. intercept
    if n <= k:
        return None
    # Build design matrix with intercept
    A = [[1.0] + list(row) for row in X]
    # normal equations: (A^T A) b = A^T y  via Gaussian elimination
    ata = [[sum(A[r][i] * A[r][j] for r in range(n)) for j in range(k)] for i in range(k)]
    aty = [sum(A[r][i] * y[r] for r in range(n)) for i in range(k)]
    # solve
    M = [row[:] + [aty[i]] for i, row in enumerate(ata)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for j in range(col, k + 1):
            M[col][j] /= pv
        for r in range(k):
            if r != col and M[r][col] != 0:
                fac = M[r][col]
                for j in range(col, k + 1):
                    M[r][j] -= fac * M[col][j]
    beta = [M[i][k] for i in range(k)]
    yhat = [sum(A[r][i] * beta[i] for i in range(k)) for r in range(n)]
    ybar = sum(y) / n
    sst = sum((v - ybar) ** 2 for v in y)
    sse = sum((y[r] - yhat[r]) ** 2 for r in range(n))
    r2 = 1.0 - sse / sst if sst > 0 else None
    adj = 1.0 - (1.0 - r2) * (n - 1) / (n - k) if r2 is not None and n > k else None
    dof = n - k
    mse = sse / dof if dof > 0 else None
    se = [None] * k
    if mse is not None:
        try:
            # inverse of ata via Gauss-Jordan on the augmented matrix [ata | I]
            inv = [ata[i][:] + [1.0 if i == j else 0.0 for j in range(k)] for i in range(k)]
            for col in range(k):
                piv = max(range(col, k), key=lambda r: abs(inv[r][col]))
                if abs(inv[piv][col]) < 1e-12:
                    inv = None
                    break
                inv[col], inv[piv] = inv[piv], inv[col]
                pv = inv[col][col]
                for j in range(col, 2 * k):
                    inv[col][j] /= pv
                for r in range(k):
                    if r != col and inv[r][col] != 0:
                        fac = inv[r][col]
                        for j in range(col, 2 * k):
                            inv[r][j] -= fac * inv[col][j]
            if inv is not None:
                for i in range(k):
                    se[i] = math.sqrt(max(0.0, mse * inv[i][k + i]))
        except Exception:
            se = [None] * k
    return {
        "beta": beta,
        "se": se,
        "r2": r2,
        "adj_r2": adj,
        "n": n,
        "k": k,
        "resid_sd": math.sqrt(mse) if mse is not None else None,
    }


# ---------------------------------------------------------------------------
# misc
# ---------------------------------------------------------------------------
def safe_div(a, b, default=None):
    try:
        if b == 0 or b is None:
            return default
        return a / b
    except Exception:
        return default


def short_exc(e):
    return f"{type(e).__name__}: {e}"


class Timer:
    def __init__(self):
        self.t0 = time.time()

    def ms(self):
        return int((time.time() - self.t0) * 1000)


def trace_snippet(e):
    return "".join(traceback.format_exception_only(type(e), e)).strip()
