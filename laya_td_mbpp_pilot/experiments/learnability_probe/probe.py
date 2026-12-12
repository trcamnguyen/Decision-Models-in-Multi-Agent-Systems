"""H1 learnability probe: features, grouped nested CV, policies and statistics. See PROTOCOL.md.

Reads the frozen artifacts through experiments/orchestrator_eval/data.py; nothing there is changed.
"""
from __future__ import annotations

import ast
import difflib
import json
import os
import re
import sys
import warnings
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
import numpy as np  # noqa: E402
from sklearn.exceptions import ConvergenceWarning  # noqa: E402
from sklearn.feature_extraction.text import TfidfVectorizer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orchestrator_eval"))
import data  # noqa: E402

SEED, REPEATS, OUTER, INNER, N_BOOT = 2026, 10, 5, 5, 10_000
DUP_RATIO = 0.8
C_GRID = (1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0)       # 1e-6 = intercept only = train-fold single-best
K_GRID = (5, 10, 20, 40, 80, 160, 10_000)                # 10_000 = all training tasks = train-fold single-best
KNN_PRIOR = 5.0                                           # pseudo-count on the training base rate
EMBED = ("BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a")
POOL = tuple(data.pool())                                 # W_A, W_D, W_E, W_F
warnings.filterwarnings("ignore", category=ConvergenceWarning)


# ------------------------------------------------------------------ inputs
def task_ids() -> list[str]:
    return [t for s in data.SPLITS for t in data.split_ids()[s]]


def labels() -> np.ndarray:
    m = data.matrix()
    return np.array([[m[t]["pass"][w] for w in POOL] for t in task_ids()], dtype=float)


def texts() -> list[str]:
    p = data.task_prompts()
    return [p[t].strip().strip('"').strip() for t in task_ids()]


TYPES = ("int", "float", "str", "bool", "NoneType", "List", "Tuple", "Dict", "Set")


def simple_features(text: str) -> list[float]:
    """Only what the router saw: the statement and the assert(s) in the prompt."""
    at = text.find("assert ")
    desc, code = (text[:at], text[at:]) if at >= 0 else (text, "")
    counts = dict.fromkeys(TYPES, 0)
    n_args = depth = n_names = 0
    top = dict.fromkeys(TYPES, 0)
    numbers = [0.0]
    try:
        tree = ast.parse(code)
    except SyntaxError:
        tree = ast.parse("")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            counts[type(node.value).__name__] = counts.get(type(node.value).__name__, 0) + 1
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                numbers.append(abs(float(node.value)))
        elif type(node).__name__ in TYPES:
            counts[type(node).__name__] += 1

    def deep(n, d=0):
        d += isinstance(n, (ast.List, ast.Tuple, ast.Dict, ast.Set))
        return max([d] + [deep(c, d) for c in ast.iter_child_nodes(n)])
    depth = deep(tree)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    if calls:
        n_args = len(calls[0].args)
        for a in calls[0].args:
            name = type(a.value).__name__ if isinstance(a, ast.Constant) else type(a).__name__
            top[name] = top.get(name, 0) + 1
        n_names = len(str(getattr(calls[0].func, "id", "")).split("_"))
    return [len(desc), len(desc.split()), np.log1p(len(code)), code.count("assert "), n_args, n_names, depth,
            np.log1p(min(max(numbers), 1e12)), len(re.findall(r"\d", desc))] + \
        [np.log1p(counts[t]) for t in TYPES] + [top[t] for t in TYPES]


@lru_cache(maxsize=None)
def features() -> dict[str, np.ndarray]:
    """Cached in features.npz; the cache is tied to the task order and prompt text."""
    path, key = HERE / "features.npz", data.sha256_text(json.dumps([EMBED, task_ids(), texts()]))
    if path.exists():
        z = np.load(path)
        if str(z["key"]) == key:
            return {k: z[k] for k in ("embed", "simple")}
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(snapshot_download(EMBED[0], revision=EMBED[1], local_files_only=True), device="cpu")
    emb = model.encode(texts(), normalize_embeddings=True, batch_size=32).astype(np.float32)
    simple = np.array([simple_features(t) for t in texts()], dtype=np.float32)
    np.savez_compressed(path, key=key, embed=emb, simple=simple)
    return {"embed": emb, "simple": simple}


@lru_cache(maxsize=None)
def groups() -> np.ndarray:
    """Connected components of near-duplicate prompts (difflib ratio > 0.8); always kept in one fold."""
    t = texts()
    parent = list(range(len(t)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for i in range(len(t)):
        for j in range(i):
            s = difflib.SequenceMatcher(None, t[i], t[j], autojunk=False)
            if s.real_quick_ratio() > DUP_RATIO and s.quick_ratio() > DUP_RATIO and s.ratio() > DUP_RATIO:
                parent[root(i)] = root(j)
    return np.unique([root(i) for i in range(len(t))], return_inverse=True)[1]


# ------------------------------------------------------------------ probes: fit on train, P(pass) per worker on test
def _logistic(Xtr, Ytr, Xte, grid):
    sc = StandardScaler().fit(Xtr)
    Xtr, Xte = sc.transform(Xtr), sc.transform(Xte)
    out = np.empty((len(grid), len(Xte), Ytr.shape[1]))
    for w in range(Ytr.shape[1]):
        y = Ytr[:, w]
        for g, C in enumerate(grid):
            if y.min() == y.max():
                out[g, :, w] = y[0]
            else:
                out[g, :, w] = LogisticRegression(C=C, max_iter=500).fit(Xtr, y).predict_proba(Xte)[:, 1]
    return out


def p_logistic(feat, Y, tr, te, grid):
    X = np.hstack([feat["embed"], feat["simple"]]).astype(float)
    return _logistic(X[tr], Y[tr], X[te], grid)


def p_simple(feat, Y, tr, te, grid):
    X = feat["simple"].astype(float)
    return _logistic(X[tr], Y[tr], X[te], grid)


def p_tfidf(feat, Y, tr, te, grid):
    t = feat["text"]
    v = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True).fit([t[i] for i in tr])
    return _logistic(v.transform([t[i] for i in tr]).toarray(), Y[tr], v.transform([t[i] for i in te]).toarray(), grid)


def p_knn(feat, Y, tr, te, grid):
    sim = feat["embed"][te].astype(float) @ feat["embed"][tr].T.astype(float)
    order, base = np.argsort(-sim, axis=1, kind="stable"), Y[tr].mean(0)
    return np.stack([(Y[tr][order[:, :k]].sum(1) + KNN_PRIOR * base) / (min(k, len(tr)) + KNN_PRIOR) for k in grid])


PROBES = {"logistic": (p_logistic, C_GRID), "knn": (p_knn, K_GRID), "tfidf": (p_tfidf, C_GRID), "simple": (p_simple, C_GRID)}


def log_loss(Y, P):
    P = np.clip(P, 1e-4, 1 - 1e-4)
    return float(-(Y * np.log(P) + (1 - Y) * np.log(1 - P)).mean())


def fit_predict(probe: str, feat: dict, Y: np.ndarray, grp: np.ndarray, tr: np.ndarray, te: np.ndarray, seed: int):
    """Inner grouped CV on `tr` picks one hyper-parameter (log-loss averaged over the 4 workers), then refit on `tr`."""
    fn, grid = PROBES[probe]
    loss = np.zeros(len(grid))
    for a, b in GroupKFold(INNER, shuffle=True, random_state=seed).split(tr, groups=grp[tr]):
        P = fn(feat, Y, tr[a], tr[b], grid)
        loss += [log_loss(Y[tr[b]], p) * len(b) for p in P]
    best = int(np.argmin(loss))                           # first = most regularised logistic on ties
    return fn(feat, Y, tr, te, (grid[best],))[0], best


def nested_cv(probe: str, feat: dict, Y: np.ndarray, grp: np.ndarray, repeats: int = REPEATS, n_train: int | None = None) -> dict:
    """Out-of-fold probabilities, probe choice and train-fold single-best choice, per repeat."""
    n = len(Y)
    P, choice, sb = np.empty((repeats, n, 4)), np.empty((repeats, n), int), np.empty((repeats, n), int)
    best = []
    for r in range(repeats):
        rng = np.random.default_rng([SEED, r])
        for f, (tr, te) in enumerate(GroupKFold(OUTER, shuffle=True, random_state=SEED + r).split(Y, groups=grp)):
            if n_train is not None and n_train < len(tr):  # learning curve: whole groups in random order
                gs = rng.permutation(np.unique(grp[tr]))
                size = np.cumsum([np.sum(grp[tr] == g) for g in gs])
                tr = tr[np.isin(grp[tr], gs[:int(np.searchsorted(size, n_train)) + 1])]
            p, b = fit_predict(probe, feat, Y, grp, tr, te, SEED + 100 * r + f)
            P[r, te], choice[r, te], sb[r, te] = p, p.argmax(1), Y[tr].mean(0).argmax()
            best.append(b)
    return {"P": P, "choice": choice, "sb": sb, "best": best}


# ------------------------------------------------------------------ statistics
def per_task(Y: np.ndarray, cv: dict) -> dict:
    """Averages over repeats: probe pass, single-best pass, one-hot choice."""
    i = np.arange(len(Y))
    return {"probe": np.mean([Y[i, c] for c in cv["choice"]], 0), "sb": np.mean([Y[i, c] for c in cv["sb"]], 0),
            "onehot": np.mean([np.eye(4)[c] for c in cv["choice"]], 0)}


def point(Y: np.ndarray, cv: dict) -> dict:
    t = per_task(Y, cv)
    acc = t["probe"].mean()
    return {"acc": float(acc), "sb": float(t["sb"].mean()), "delta": float(acc - t["sb"].mean()),
            "lift": float(acc - (t["onehot"].mean(0) * Y.mean(0)).sum()),
            "log_loss": float(np.mean([log_loss(Y, p) for p in cv["P"]]))}


@lru_cache(maxsize=None)
def boot_weights(key: tuple) -> np.ndarray:
    """Cluster bootstrap over near-duplicate groups: weight of every task in each resample."""
    g = np.array(key)
    k = g.max() + 1
    return np.random.default_rng(SEED).multinomial(k, np.full(k, 1 / k), size=N_BOOT)[:, g].astype(np.float32)


def boot_ci(grp: np.ndarray, v: np.ndarray) -> list[float]:
    W = boot_weights(tuple(grp.tolist()))
    return [float(x) for x in np.percentile(W @ v / W.sum(1), [2.5, 97.5])]


def lift_ci(grp, Y, t) -> list[float]:
    W = boot_weights(tuple(grp.tolist()))
    s = W.sum(1)
    b = W @ t["probe"] / s - ((W @ t["onehot"] / s[:, None]) * (W @ Y / s[:, None])).sum(1)
    return [float(x) for x in np.percentile(b, [2.5, 97.5])]


def auc(Y: np.ndarray, cv: dict) -> dict:
    """Per-worker AUC (mostly task difficulty) and pairwise AUC on tasks where exactly one of two workers passes (routing)."""
    out = {w: float(np.mean([roc_auc_score(Y[:, i], p[:, i]) for p in cv["P"]])) for i, w in enumerate(POOL)}
    for i in range(4):
        for j in range(i):
            m = Y[:, i] != Y[:, j]
            out[f"{POOL[i]}-{POOL[j]}"] = float(np.mean([roc_auc_score(Y[m, i] > Y[m, j], (p[:, i] - p[:, j])[m]) for p in cv["P"]]))
    return out


# ------------------------------------------------------------------ positive control
def planted(feat: dict, rng: np.random.Generator, gain: float, rates: np.ndarray, sigma: float) -> tuple[np.ndarray, dict]:
    """Synthetic outcomes with a linear routing signal whose best possible gain over single-best is `gain`.

    logit P(pass_iw) = a_w + sigma * d_i + s * v_w * z_i;  z = random direction in the top-20 PCs of the real features,
    v = random zero-mean worker contrast, d_i = task difficulty unrelated to the features. a_w keeps the real pass
    rates, s is found by bisection. Best possible = choosing argmax_w P(pass | z) with the true parameters.
    """
    X = StandardScaler().fit_transform(np.hstack([feat["embed"], feat["simple"]]).astype(float))
    U, S, _ = np.linalg.svd(X - X.mean(0), full_matrices=False)
    z = (U[:, :20] * S[:20]) @ rng.normal(size=20)
    z = (z - z.mean()) / z.std()
    nodes, weights = np.polynomial.hermite_e.hermegauss(21)
    weights = weights / weights.sum()
    sig = lambda x: 1 / (1 + np.exp(-np.clip(x, -40, 40)))      # noqa: E731
    for _ in range(50):
        v = rng.normal(size=4)
        v = (v - v.mean()) / np.linalg.norm(v - v.mean())

        def model(s):
            lo, hi = np.full(4, -60.0), np.full(4, 60.0)
            for _ in range(45):
                a = (lo + hi) / 2
                m = (sig(a + (s * v * z[:, None])[..., None].transpose(0, 2, 1) + sigma * nodes[None, :, None]) * weights[None, :, None]).sum(1)
                up = m.mean(0) < rates
                lo, hi = np.where(up, a, lo), np.where(up, hi, a)
            return a, m
        if gain == 0:
            a, m = model(0.0)
            s = 0.0
            break
        lo, hi = 0.0, 40.0
        a, m = model(hi)
        if m.max(1).mean() - rates.max() < gain:            # this contrast cannot reach the target: redraw
            continue
        for _ in range(25):
            s = (lo + hi) / 2
            a, m = model(s)
            lo, hi = (s, hi) if m.max(1).mean() - rates.max() < gain else (lo, s)
        break
    else:
        raise RuntimeError(f"gain {gain} not reachable")
    P = sig(a + s * v * z[:, None] + sigma * rng.normal(size=(len(z), 1)))
    Y = (rng.random(P.shape) < P).astype(float)
    return Y, {"s": float(s), "best_gain": float(m.max(1).mean() - rates.max()), "oracle_gap": float(Y.max(1).mean() - Y.mean(0).max()),
               "discriminating": float((Y.max(1) != Y.min(1)).mean())}
