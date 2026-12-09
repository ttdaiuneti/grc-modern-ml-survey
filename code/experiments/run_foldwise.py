"""Downstream experiments with standardisation fitted inside each training fold
(revision 2, reviewer request).

In run_e1.py and run_ablation.py every attribute was z-scored once on the whole
dataset before the cross-validation split, so test objects contributed to the
means and standard deviations.  Here the scaler is fitted on the training part
of each fold and then applied, unchanged, to the test part.  Rankings
(importance scores) and both classifiers see only the training-fold transform.

Everything else is as in run_e1.py / run_ablation.py: same datasets and row
order, same seeds, same StratifiedKFold splits, same rankers, same classifiers.
With --scaling global the script standardises the whole dataset first and must
reproduce data/raw_downstream.csv and data/ablation/down_*.csv exactly; this is
the reproduction check for the new code path.

Outputs (one CSV per unit, resumable):
  <out>/main/down_<dataset>.csv                 all rankers of run_e1.py
  <out>/ablation/down_<dataset>_<method>_<cfg>.csv   settings of run_ablation.py

Usage:
  python3 run_foldwise.py [--scaling fold|global] [--out DIR] [--workers N]
                          [--only DATASET ...] [--part main|ablation|all]
"""
import argparse
import os
import sys
import time
import warnings
from multiprocessing import Pool

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(__file__))
import importance as imp
from datasets import _loaders
from run_e1 import SEEDS, RANKERS, UNION_METHODS, _eval_fold
from run_ablation import NRS_K, PAI_CFG, cfg_name, scorer

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))


def load_raw(cap_n=600):
    """Same rows and order as datasets.load_all, but without standardisation."""
    out = []
    for name, loader in _loaders().items():
        X, y = loader()
        X = np.asarray(X, dtype=float)
        y = np.asarray(y)
        mask = ~np.isnan(X).any(axis=1)
        X, y = X[mask], y[mask]
        if X.shape[0] > cap_n:
            rng = np.random.RandomState(0)
            idx = rng.permutation(X.shape[0])[:cap_n]
            X, y = X[idx], y[idx]
        out.append((name, X, y))
    return out


def fold_data(X, tr, te, scaling):
    """Return (X_tr, X_te); with 'fold' the scaler is fitted on X[tr] only."""
    if scaling == "fold":
        sc = StandardScaler().fit(X[tr])
        return sc.transform(X[tr]), sc.transform(X[te])
    return X[tr], X[te]


def interleave(o1, o2, k):
    sel, i1, i2 = [], 0, 0
    while len(sel) < k:
        if i1 < len(o1) and o1[i1] not in sel:
            sel.append(int(o1[i1]))
        i1 += 1
        if len(sel) >= k:
            break
        if i2 < len(o2) and o2[i2] not in sel:
            sel.append(int(o2[i2]))
        i2 += 1
        if i1 >= len(o1) and i2 >= len(o2):
            break
    return np.array(sel[:k])


def run_main(args):
    name, X, y, scaling, out = args
    f = os.path.join(out, "main", f"down_{name}.csv")
    if os.path.exists(f):
        return name, "skip"
    t_start = time.perf_counter()
    n, d = X.shape
    rows = []
    base = dict(dataset=name, n=n, d=d)
    for seed in SEEDS:
        skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
        for fold, (tr, te) in enumerate(skf.split(X, y), start=1):
            X_tr, X_te = fold_data(X, tr, te, scaling)
            y_tr, y_te = y[tr], y[te]
            scores, times = {}, {}
            for m in RANKERS:
                t0 = time.perf_counter()
                scores[m] = imp.METHODS[m](X_tr, y_tr)
                times[m] = time.perf_counter() - t0
            sets = []
            for m in RANKERS:
                order = np.argsort(-scores[m])
                sets += [(m, k, order[:k], times[m]) for k in range(1, d + 1)]
            for u, (m1, m2) in UNION_METHODS.items():
                o1, o2 = np.argsort(-scores[m1]), np.argsort(-scores[m2])
                sets += [(u, k, interleave(o1, o2, k), times[m1] + times[m2])
                         for k in range(1, d + 1)]
            sets.append(("all_features", d, np.arange(d), 0.0))
            for m, k, sel, t_red in sets:
                a3, asvm, t_ev = _eval_fold(X_tr, y_tr, X_te, y_te, sel)
                rows.append(dict(base, seed=seed, fold=fold, method=m,
                                 k_selected=k,
                                 selected_features="|".join(map(str, sorted(sel.tolist()))),
                                 acc_3nn=a3, acc_svm_rbf=asvm,
                                 time_reduct_sec=t_red, time_eval_sec=t_ev))
    pd.DataFrame(rows).to_csv(f, index=False)
    return name, f"{time.perf_counter() - t_start:.0f}s"


def run_abl(args):
    name, X, y, method, cfg, scaling, out = args
    tag = f"{name}_{method}_{cfg_name(method, cfg)}"
    f = os.path.join(out, "ablation", f"down_{tag}.csv")
    if os.path.exists(f):
        return tag, "skip"
    t_start = time.perf_counter()
    score = scorer(method, cfg)
    d = X.shape[1]
    rows = []
    for seed in SEEDS:
        skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
        for fold, (tr, te) in enumerate(skf.split(X, y), start=1):
            X_tr, X_te = fold_data(X, tr, te, scaling)
            t0 = time.perf_counter()
            s = score(X_tr, y[tr])
            t_red = time.perf_counter() - t0
            order = np.argsort(-s)
            for k in range(1, d + 1):
                a3, asvm, t_ev = _eval_fold(X_tr, y[tr], X_te, y[te], order[:k])
                rows.append(dict(dataset=name, d=d, seed=seed, fold=fold,
                                 method=method, config=cfg_name(method, cfg),
                                 k_selected=k, acc_3nn=a3, acc_svm_rbf=asvm,
                                 time_reduct_sec=t_red, time_eval_sec=t_ev))
    pd.DataFrame(rows).to_csv(f, index=False)
    return tag, f"{time.perf_counter() - t_start:.0f}s"


def _dispatch(u):
    return run_main(u[1:]) if u[0] == "main" else run_abl(u[1:])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scaling", choices=["fold", "global"], default="fold")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "..", "data", "foldwise"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--part", choices=["main", "ablation", "all"], default="all")
    a = ap.parse_args()
    for sub in ("main", "ablation"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)

    data = load_raw()
    if a.scaling == "global":
        data = [(nm, StandardScaler().fit_transform(X), y) for nm, X, y in data]
    if a.only:
        data = [t for t in data if t[0] in a.only]

    units = []
    if a.part in ("main", "all"):
        units += [("main", nm, X, y, a.scaling, a.out) for nm, X, y in data]
    if a.part in ("ablation", "all"):
        units += [("abl", nm, X, y, "nrs", k, a.scaling, a.out) for nm, X, y in data for k in NRS_K]
        units += [("abl", nm, X, y, "pai", c, a.scaling, a.out) for nm, X, y in data for c in PAI_CFG]
    # expensive units first so the pool stays busy
    def cost(u):
        X = u[2]
        heavy = u[0] == "main" or u[4] == "pai"
        return (not heavy, -X.shape[0] * X.shape[1])
    units.sort(key=cost)
    with Pool(a.workers) as pool:
        for tag, status in pool.imap_unordered(_dispatch, units):
            print(f"{tag}: {status}", flush=True)
