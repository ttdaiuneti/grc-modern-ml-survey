"""
Regenerate every data table in the manuscript from the raw experiment CSVs.

Single source of truth: the CSVs under E1-experiments/.  Each table is written
to tables/<label>.tex and \input by the section that displays it, so no number
is ever hand-transcribed.  Run verify_tables.py afterwards to audit.
"""
import os
DATA = os.environ.get("GRC_DATA",
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "..", "..", "data") + os.sep)
import os
import re
import numpy as np
import pandas as pd
from scipy import stats

RAW = DATA
ds = pd.read_csv(RAW + "raw_downstream.csv")
kscale = pd.read_csv(RAW + "raw_knn_scale.csv")
coding = pd.read_csv(DATA + "fulltext_coding.csv")
imp = pd.read_csv(RAW + "raw_importance.csv")
st = pd.read_csv(RAW + "raw_structure.csv")

DATASETS = ['iris', 'wine', 'ionosphere', 'sonar', 'glass',
            'ecoli', 'heart', 'parkinsons', 'seeds', 'wdbc']
NAME = {'iris': 'Iris', 'wine': 'Wine', 'ionosphere': 'Ionosphere',
        'sonar': 'Sonar', 'glass': 'Glass', 'ecoli': 'Ecoli',
        'heart': 'Heart', 'parkinsons': 'Parkinsons', 'seeds': 'Seeds',
        'wdbc': 'WDBC'}

# Where to write the .tex files (verify_tables.py points this at a temp dir so
# an audit never mutates the manuscript).
OUT = os.environ.get("GRC_TABLES_OUT", "tables")
# Float placement: "!htbp" for the Springer sn-jnl build, "pos=!htbp" for the
# Elsevier CAS build.  Set GRC_TABLE_PLACEMENT to override.
PLACEMENT = os.environ.get("GRC_TABLE_PLACEMENT", "!htbp")
# Layout style.  "elsevier" (default): a plain \begin{table} with \small and a
# long descriptive caption -- the Elsevier CAS manuscript in paper/.  "springer":
# the compact \begin{surveytable} wrapper used by the Artificial Intelligence
# Review submission in AIR/ -- a short caption plus a separate footnotesize
# "Notes." block carrying the same descriptive text.  The data rows are byte
# identical between the two; only the wrapper, font and caption/notes split
# differ.  Set GRC_TABLE_STYLE=springer to emit the AIR layout.
STYLE = os.environ.get("GRC_TABLE_STYLE", "elsevier")

# Short captions for the Springer layout, keyed by \label.  The long caption
# emitted below becomes the "Notes." text unless overridden in SPRINGER_NOTES.
SPRINGER_CAPTION = {
    "tab:allfeats": "Best-subset versus all-features 3-NN accuracy.",
    "tab:rho": "Agreement between PAI and NRS importance rankings.",
    "tab:pai_range": "Association between PAI importance and feature range.",
    "tab:structure": "Structure preservation: PAI versus NRS.",
    "tab:iris_top": "Top-ranked attributes and single-feature accuracy on Iris.",
    "tab:knn_scale": "Sensitivity of local structure metrics to neighbourhood size.",
    "tab:practice": "Reporting practices in the full-text sample.",
    "tab:practice_detail": "Per-paper reporting-practice coding for the Axis-1 corpus.",
    "tab:selection": "Margin over the all-features baseline under pre-specified"
                     " and post-hoc selection rules.",
}
SPRINGER_NOTES = {
    "tab:iris_top": ("Iris: $n=150$, $d=4$. Each attribute maximises mean\n"
                     "importance over five seed subsamples. Accuracy is mean "
                     "$\\pm$ SD over\n25 cross-validation runs (5 folds $\\times$ "
                     "5 seeds), using that attribute only."),
}

os.makedirs(OUT, exist_ok=True)


def _slice_caption(body):
    """Return (caption_text, rest_without_caption_line) from a generated body."""
    i = body.index(r"\caption{") + len(r"\caption{")
    depth = 1
    j = i
    while depth:
        if body[j] == "{":
            depth += 1
        elif body[j] == "}":
            depth -= 1
        j += 1
    return body[i:j - 1]


def _to_springer(label, body):
    """Rewrite an Elsevier \\begin{table} body into the AIR surveytable layout."""
    caption = _slice_caption(body)
    notes = SPRINGER_NOTES.get(label, caption)
    short = SPRINGER_CAPTION[label]
    colspec = re.search(r"\\begin\{tabular\}\{([^}]*)\}", body).group(1)
    rows = body.split("\\begin{tabular}{" + colspec + "}\n", 1)[1]
    rows = rows.split("\n\\end{tabular}", 1)[0]
    tabcolsep = re.search(r"\n(\\setlength\\tabcolsep\{[^}]*\})\n", body)
    out = [r"\begin{surveytable}{1}",
           r"\caption{" + short + "}",
           r"\label{" + label + "}",
           r"\centering\fontsize{8.5}{10.5}\selectfont",
           r"\renewcommand{\arraystretch}{1.12}"]
    if tabcolsep:
        out.append(tabcolsep.group(1))
    out.append(r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}"
               + colspec + r"@{}}")
    out.append(rows)
    out += [r"\end{tabular*}",
            r"\par\vspace{4pt}",
            r"{\fontsize{8}{9.5}\selectfont",
            r"\leftskip=0pt\rightskip=0pt plus 1fil\parfillskip=0pt\parindent=0pt",
            r"\textit{Notes.} " + notes + r"\par}",
            r"\end{surveytable}"]
    return "\n".join(out)


def corrected_resampled_t(diff, test_train_ratio=0.25):
    """Two-sided p of the corrected resampled t-test (Nadeau & Bengio 2003;
    Bouckaert & Frank 2004) for J = repeats x folds paired differences from
    repeated k-fold CV: the variance is inflated by n_test/n_train (1/4 for
    5-fold) to account for overlapping training sets."""
    J, v = len(diff), np.var(diff, ddof=1)
    if v == 0:
        return 1.0
    t = np.mean(diff) / np.sqrt((1.0 / J + test_train_ratio) * v)
    return 2 * stats.t.sf(abs(t), J - 1)


def holm(pvals):
    """Holm step-down adjusted p-values, preserving input order."""
    order, prev, out = np.argsort(pvals), 0.0, [0.0] * len(pvals)
    for rank, i in enumerate(order):
        prev = min(1.0, max(prev, (len(pvals) - rank) * pvals[i]))
        out[i] = prev
    return out


def write(label, body):
    tex_label = re.search(r"\\label\{([^}]*)\}", body).group(1)
    if STYLE == "springer":
        header = ("% AUTO-GENERATED by gen_tables.py (GRC_TABLE_STYLE=springer)"
                  " -- do not edit by hand.\n"
                  "% Regenerate:  GRC_TABLE_STYLE=springer python3 gen_tables.py"
                  "   Audit:  python3 verify_tables.py\n")
        body = _to_springer(tex_label, body)
    else:
        header = ("% AUTO-GENERATED by gen_tables.py -- do not edit by hand.\n"
                  "% Regenerate:  python3 gen_tables.py"
                  "   Audit:  python3 verify_tables.py\n")
        body = body.replace(r"\begin{table}[!htbp]",
                            r"\begin{table}[" + PLACEMENT + "]")
    with open(f"{OUT}/{label}.tex", "w") as f:
        f.write(header)
        f.write(body.rstrip() + "\n")
    print(f"  wrote {OUT}/{label}.tex")


# ── tab:allfeats — best-k vs all-features, with paired test ──────────────────
rows, praw, pcorr = [], [], []
for d in DATASETS:
    sub = ds[ds.dataset == d]
    allf = sub[sub.method == 'all_features'].set_index(['seed', 'fold'])['acc_3nn']
    per = sub.groupby(['method', 'k_selected'])['acc_3nn'].mean()
    bi = per.idxmax()
    best = sub[(sub.method == bi[0]) & (sub.k_selected == bi[1])] \
        .set_index(['seed', 'fold'])['acc_3nn']
    j = best.index.intersection(allf.index)
    diff = best[j] - allf[j]
    praw.append(1.0 if diff.abs().sum() == 0
                else stats.wilcoxon(best[j], allf[j]).pvalue)
    pcorr.append(corrected_resampled_t(diff.values))
    rows.append(dict(name=NAME[d], n=int(sub.n.iloc[0]), d=int(sub.d.iloc[0]),
                     am=allf[j].mean() * 100, asd=allf[j].std(ddof=1) * 100,
                     bm=best[j].mean() * 100, bsd=best[j].std(ddof=1) * 100,
                     k=int(bi[1]), delta=diff.mean() * 100))

body = [r"""\begin{table}[!htbp]
\caption{Best-$k$ 3-NN accuracy (maximised over methods and
$k \in \{1,\ldots,d\}$) versus all-features baseline.  Mean $\pm$ SD over
5~folds $\times$ 5~seeds.  $\Delta$ is the margin in percentage points;
$p^{\mathrm{W}}$ is a paired Wilcoxon signed-rank test over the 25
matched fold--seed pairs, which treats them as independent; $p^{\mathrm{C}}$
is the corrected resampled $t$-test, which allows for the overlap of training
sets across folds.  Both are Holm-corrected for the ten comparisons and both
are exploratory, because $(\text{method},k)$ is chosen on the same results.DAGGER_NOTE}
\label{tab:allfeats}
\centering\small
\setlength\tabcolsep{4pt}
\begin{tabular}{lrrccrrrr}
\toprule
Dataset & $n$ & $d$ & All-feat acc. & Best-$k$ acc. & $k^*$ & $\Delta$ (pp) & $p^{\mathrm{W}}$ & $p^{\mathrm{C}}$ \\
\midrule"""]
fmt_p = lambda ph: r"$<0.001$" if ph < 0.001 else f"${ph:.3f}$"
for r, ph, pc in zip(rows, holm(praw), holm(pcorr)):
    dag = r"$\dagger$" if r['k'] == r['d'] else ""
    ps = fmt_p(ph) + " & " + fmt_p(pc)
    body.append(f"{r['name']:11s}& {r['n']:3d} & {r['d']:2d} & "
                f"${r['am']:.1f} \\pm {r['asd']:.1f}$\\% & "
                f"${r['bm']:.1f} \\pm {r['bsd']:.1f}$\\% & "
                f"{r['k']}{dag} & ${r['delta']:+.2f}$ & {ps} \\\\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
# the dagger note is printed only when some dataset's best k is the full set
_dag = [r['name'] for r in rows if r['k'] == r['d']]
body[0] = body[0].replace("DAGGER_NOTE", (
    "\n$\\dagger$ marks the dataset where best-$k = d$, i.e.\\ no strict subset\n"
    "strictly outperforms the full feature set.") if _dag else "")
write("tab_allfeats", "\n".join(body))

# ── tab:rho — Spearman PAI vs NRS ───────────────────────────────────────────
rows_rho, rhos, ds_rho = [], [], []
for d in DATASETS:
    sub = imp[imp.dataset == d]
    a = sub[sub.method == 'pai'].groupby('attribute_j')['importance_score'].mean()
    b = sub[sub.method == 'nrs'].groupby('attribute_j')['importance_score'].mean()
    c = a.index.intersection(b.index)
    r, pv = stats.spearmanr(a[c], b[c])
    rhos.append(r); ds_rho.append(len(c))
    rows_rho.append(f"{NAME[d]:11s}& {len(c):2d} & ${r:+.2f}$ & ${pv:.2f}$ \\\\")
# heterogeneity of the Fisher-z values (weights d - 3) and a sign test
_z = np.arctanh(rhos); _w = np.array(ds_rho) - 3.0
_Q = float((_w * (_z - (_w * _z).sum() / _w.sum()) ** 2).sum())
_I2 = 100 * (_Q - (len(rhos) - 1)) / _Q
_pQ = stats.chi2.sf(_Q, len(rhos) - 1)
_npos = int(sum(r > 0 for r in rhos))
_psign = stats.binomtest(_npos, len(rhos), 0.5).pvalue
_words = ['zero','one','two','three','four','five','six','seven','eight','nine','ten']
body = [r"""\begin{table}[!htbp]
\caption{Spearman $\rho$ between PAI and NRS importance rankings per dataset
(mean importance over 5 seeds before ranking; $d$ = number of attributes,
which is also the sample size for the Spearman test).
With $d=4$ only $|\rho|=1$ reaches $p<0.05$; with $d=7$, $|\rho|\geq 0.79$ is needed.
""" + f"Heterogeneity of the Fisher-$z$ values: $Q = {_Q:.1f}$, $I^2 = {_I2:.0f}\\%$ "
    f"({len(rhos) - 1} df, $p={_pQ:.3f}$).  {_words[_npos].capitalize()} of the ten "
    f"correlations are positive ($p = {_psign:.2f}$, two-sided binomial)." + r"""}
\label{tab:rho}
\centering\small
\begin{tabular}{lccc}
\toprule
Dataset & $d$ & $\rho$ & $p$-value \\
\midrule"""] + rows_rho
body.append(r"\midrule")
body.append(f"Mean (10)  & --- & ${np.mean(rhos):.3f}$ & --- \\\\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_rho", "\n".join(body))

# ── tab:pai_range — Spearman PAI vs range ───────────────────────────────────
body = [r"""\begin{table}[!htbp]
\caption{Spearman $\rho$ between mean PAI score and
$\mathrm{range}(a_j)$ per dataset.  Data is z-score standardised,
so range variation across features reflects kurtosis and outlier
structure, not raw measurement scale.}
\label{tab:pai_range}
\centering\small
\begin{tabular}{lccc}
\toprule
Dataset & $d$ & $\rho(\text{PAI},\text{range})$ & $p$ \\
\midrule"""]
prs = []
for d in DATASETS:
    g = imp[(imp.dataset == d) & (imp.method == 'pai')].groupby('attribute_j').agg(
        pai=('importance_score', 'mean'), rng=('pai_bound', 'mean'))
    r, pv = stats.spearmanr(g.pai, g.rng)
    prs.append(r)
    ps = r"$<0.001$" if pv < 0.001 else f"${pv:.3f}$"
    body.append(f"{NAME[d]:11s}& {len(g):2d} & ${r:+.2f}$ & {ps} \\\\")
body.append(r"\midrule")
body.append(f"Mean (10)  & --- & ${np.mean(prs):+.2f}$ & --- \\\\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_pai_range", "\n".join(body))

# ── tab:structure — structure preservation, all columns over k<d ────────────
body = [r"""\begin{table}[!htbp]
\caption{Structure-preservation comparison, PAI vs NRS (10 datasets).
The Wasserstein distance between persistence diagrams is lower-is-better
(PAI's own metric); the others are higher-is-better and are not algebraically
tied to PAI's objective.  Trustworthiness and $K$-NN overlap share a
neighbourhood-size parameter, fixed here at $K=10$ and ablated in
Table~\ref{tab:knn_scale}.  Means, SDs, win counts
and tests all use the same aggregation: one value per dataset, averaged over
$k<d$.  $p$-values: dataset-level paired Wilcoxon signed-rank
($n=10$, two-sided).}
\label{tab:structure}
\centering\small
\begin{tabular}{lcccc}
\toprule
Metric & PAI (mean $\pm$ SD) & NRS (mean $\pm$ SD) & PAI wins / 10 & $p$ \\
\midrule"""]
LABEL = {'wass_persist': r'Wasserstein (diagrams)',
         'knn_overlap': r'$K$-NN overlap',
         'trustworthiness': r'Trustworthiness',
         'cluster_ari': r'Cluster ARI'}
for metric, lower_better, fmt in [('wass_persist', True, '.1f'),
                                  ('knn_overlap', False, '.3f'),
                                  ('trustworthiness', False, '.3f'),
                                  ('cluster_ari', False, '.3f')]:
    P, N = [], []
    for d in DATASETS:
        sub = st[st.dataset == d]
        sub = sub[sub.k_selected < sub['d'].iloc[0]]
        m = sub.groupby('method')[metric].mean()
        if 'pai' in m and 'nrs' in m:
            P.append(m['pai']); N.append(m['nrs'])
    P, N = np.array(P), np.array(N)
    wins = int(np.sum(P < N) if lower_better else np.sum(P > N))
    pv = stats.wilcoxon(P, N).pvalue
    body.append(f"{LABEL[metric]:24s}& ${P.mean():{fmt}} \\pm {P.std(ddof=1):{fmt}}$ "
                f"& ${N.mean():{fmt}} \\pm {N.std(ddof=1):{fmt}}$ "
                f"& {wins}/10 & ${pv:.3f}$ \\\\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_structure", "\n".join(body))

# ── tab:iris_top ────────────────────────────────────────────────────────────
ATTR = {0: r'sepal length', 1: r'sepal width',
        2: r'petal length', 3: r'petal width'}
body = [r"""\begin{table}[!htbp]
\caption{Top-ranked attribute by method on Iris ($n=150$, $d=4$).  The
top-1 attribute is the arg-max of mean importance over the five seed
subsamples; the accuracies are mean $\pm$ SD over the 25 cross-validation
runs (5 folds $\times$ 5 seeds) using only that attribute. PAI
selects the attribute whose removal most disrupts the persistence diagram;
NRS selects the most discriminative attribute for the class label.}
\label{tab:iris_top}
\centering\small
\begin{tabular}{lccc}
\toprule
Method & Top-1 attribute & 3-NN acc.\ (top-1) & SVM acc.\ (top-1) \\
\midrule"""]
for m, lab in [('pai', 'PAI'), ('nrs', 'NRS')]:
    top = int(imp[(imp.dataset == 'iris') & (imp.method == m)]
              .groupby('attribute_j')['importance_score'].mean().idxmax())
    sub = ds[(ds.dataset == 'iris') & (ds.method == m) & (ds.k_selected == 1)]
    body.append(f"{lab}  & {ATTR[top]}  & "
                f"${sub.acc_3nn.mean()*100:.1f} \\pm {sub.acc_3nn.std(ddof=1)*100:.1f}$\\% & "
                f"${sub.acc_svm_rbf.mean()*100:.1f} \\pm {sub.acc_svm_rbf.std(ddof=1)*100:.1f}$\\% \\\\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_iris_top", "\n".join(body))

# ── tab:knn_scale — both K-parameterised metrics, ablated on the same grid ──
body = [r"""\begin{table}[!htbp]
\caption{Ablation of the neighbourhood parameter $K$ shared by the two
local structure metrics.  Feature subsets are exactly those of
Table~\ref{tab:structure}; only $K$ changes.  Each row aggregates over $k<d$
per dataset, then compares PAI with NRS by dataset-level paired Wilcoxon
signed-rank ($n=10$, two-sided); $\Delta = \mathrm{PAI}-\mathrm{NRS}$, and
$^{*}$ marks $p<0.05$.  $K=10$ is the value used in
Table~\ref{tab:structure}.}
\label{tab:knn_scale}
\centering\small
\begin{tabular}{ccccc}
\toprule
$K$ & PAI & NRS & $\Delta$ & PAI wins / 10 & $p$ \\
\midrule
\multicolumn{6}{l}{\emph{$K$-NN overlap} (higher is better)} \\"""]
body[0] = body[0].replace(r"\begin{tabular}{ccccc}", r"\begin{tabular}{cccccc}")


def panel(metric):
    out = []
    for K in sorted(kscale.knn_K.unique()):
        P, N = [], []
        for d in DATASETS:
            sub = kscale[(kscale.dataset == d) & (kscale.knn_K == K)]
            sub = sub[sub.k_selected < sub['d'].iloc[0]]
            m = sub.groupby('method')[metric].mean()
            P.append(m['pai']); N.append(m['nrs'])
        P, N = np.array(P), np.array(N)
        if np.isnan(P).any():
            continue
        pv = stats.wilcoxon(P, N).pvalue
        mark = r"\,$^{*}$" if pv < 0.05 else ""
        out.append(f"{K:2d} & ${P.mean():.3f}$ & ${N.mean():.3f}$ & "
                   f"${P.mean()-N.mean():+.3f}$ & {int((P>N).sum())}/10 & "
                   f"${pv:.3f}${mark} \\\\")
    return out


body += panel("knn_overlap")
body.append(r"\addlinespace")
body.append(r"\multicolumn{6}{l}{\emph{Trustworthiness} (higher is better)} \\")
body += panel("trustworthiness")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_knn_scale", "\n".join(body))

# ── tab:practice — reporting practice, aggregate ────────────────────────────
FIELDS = [("all_features_baseline", "All-features baseline reported"),
          ("reports_dispersion",    "Dispersion (SD or per-fold) reported"),
          ("significance_test",     "Statistical significance test run"),
          ("hyperparam_ablation",   "Own hyperparameter ablated")]
FN = [f for f, _ in FIELDS]

lit_log = pd.read_csv(DATA + "literature_log.csv")
AXIS1_TOTAL = int((lit_log["truc"] == "1").sum())
corpus = coding[coding.log_id.notna() & (coding.log_id.astype(str) != "")]
N, NC = len(coding), len(corpus)
body = [r"""\begin{table}[!htbp]
\caption{Reporting practice in attribute-reduction papers read at full text.
Each cell is a presence/absence judgement made from the experimental section
only; the coding and the supporting quotation for every cell are released
with the paper.  Column~2 covers all """ + str(N) + r""" papers
coded; column~3 restricts to the """ + str(NC) + r""" that are members of this
survey's Axis-1 corpus (Appendix~\ref{app:search}), i.e.\ """ + str(NC) + r"""
of the """ + str(AXIS1_TOTAL) + r""" Axis-1 papers.}
\label{tab:practice}
\centering\small
\begin{tabular}{lcc}
\toprule
Practice & All coded ($n=""" + str(N) + r"""$) & Axis-1 corpus ($n=""" + str(NC) + r"""$) \\
\midrule"""]
for f, label in FIELDS:
    a, b = int(coding[f].sum()), int(corpus[f].sum())
    body.append(f"{label} & {a}/{N} & {b}/{NC} \\\\")
body.append(r"\midrule")
body.append(f"\\textbf{{All four}} & {int((coding[FN].sum(axis=1)==4).sum())}/{N} & "
            f"{int((corpus[FN].sum(axis=1)==4).sum())}/{NC} \\\\")
body.append(f"\\textbf{{None of the four}} & {int((coding[FN].sum(axis=1)==0).sum())}/{N} & "
            f"{int((corpus[FN].sum(axis=1)==0).sum())}/{NC} \\\\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_practice", "\n".join(body))

# ── tab:practice_detail — per-paper, corpus members (appendix) ──────────────
body = [r"""\begin{table}[!htbp]
\caption{Per-paper coding for the """ + str(NC) + r""" Axis-1 corpus papers read at
full text.  B~= all-features baseline; D~= dispersion; S~= significance test;
A~= own-hyperparameter ablation.  $\bullet$~= present, --~= absent.  The
quotation supporting each judgement is released with the paper.}
\label{tab:practice_detail}
\centering\small
\begin{tabular}{lcccc}
\toprule
Paper & B & D & S & A \\
\midrule"""]
mark = lambda v: r"$\bullet$" if int(v) else "--"
for r_ in corpus.sort_values("log_id").itertuples():
    name = f"{r_.first_author} {r_.year}"
    body.append(f"{name} & " +
                " & ".join(mark(getattr(r_, f)) for f in FN) + r" \\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_practice_detail", "\n".join(body))



# ── tab:selection — margin under pre-specified vs post-hoc selection ─────────
# Every row is one mean over the ten datasets (datasets are the unit of
# analysis, so no fold-dependence enters the interval).  The point of the
# table is the contrast between the rows fixed in advance and the last row,
# whose (method, k) is the arg-max over the same values it is scored on.
def _margin_ci(vals):
    v = np.asarray(vals, float)
    n = len(v)
    m = v.mean()
    se = v.std(ddof=1) / np.sqrt(n)
    lo, hi = stats.t.interval(0.95, n - 1, loc=m, scale=se)
    return m, lo, hi


def _fixed_k(method, frac):
    out = []
    for d in DATASETS:
        s_ = ds[ds.dataset == d]
        dim = int(s_['d'].iloc[0])
        base = s_[s_.method == 'all_features']['acc_3nn'].mean()
        k = max(1, int(np.ceil(dim * frac)))
        sub = s_[(s_.method == method) & (s_.k_selected == k)]['acc_3nn']
        if len(sub):
            out.append((sub.mean() - base) * 100)
    return out


def _posthoc():
    out = []
    for d in DATASETS:
        s_ = ds[ds.dataset == d]
        base = s_[s_.method == 'all_features'].set_index(['seed', 'fold'])['acc_3nn']
        per = s_.groupby(['method', 'k_selected'])['acc_3nn'].mean()
        bi = per.idxmax()
        best = s_[(s_.method == bi[0]) & (s_.k_selected == bi[1])] \
            .set_index(['seed', 'fold'])['acc_3nn']
        j = best.index.intersection(base.index)
        out.append((best[j] - base[j]).mean() * 100)
    return out


body = [r"""\begin{table}[!htbp]
\caption{Each entry is the mean margin over the all-features baseline across
the ten datasets, in percentage points, with a 95\% $t$ interval over the ten
dataset values; the dataset is the unit of analysis.  $d$ is the number of
attributes.}
\label{tab:selection}
\centering\small
\setlength\tabcolsep{4pt}
\begin{tabular}{lclc}
\toprule
\multicolumn{2}{l}{\emph{NRS, $k$ fixed in advance}} &
\multicolumn{2}{l}{\emph{Other selectors, $k=\lceil d/2 \rceil$ fixed in advance}} \\
\midrule"""]
def _cell(vals, bold=False):
    m, lo, hi = _margin_ci(vals)
    mm = f"\\mathbf{{{m:+.2f}}}" if bold else f"{m:+.2f}"
    return f"${mm}$ $[{lo:+.2f},\\,{hi:+.2f}]$"
left = [(r"$k=\lceil d/4 \rceil$", 0.25), (r"$k=\lceil d/3 \rceil$", 1/3),
        (r"$k=\lceil d/2 \rceil$", 0.5), (r"$k=\lceil 2d/3 \rceil$", 2/3),
        (r"$k=\lceil 3d/4 \rceil$", 0.75)]
right = [('ReliefF', 'relieff'), ('Mutual information', 'mutual_info'),
         ('PAI', 'pai'), ('Variance', 'variance')]
for i, (llab, frac) in enumerate(left):
    lc = _cell(_fixed_k('nrs', frac))
    if i < len(right):
        rlab, meth = right[i]
        rc = f"{rlab} & {_cell(_fixed_k(meth, 0.5))}"
    else:
        rc = "&"
    body.append(f"{llab} & {lc} & {rc} \\\\")
body.append(r"\midrule")
body.append(r"\multicolumn{3}{l}{\emph{Chosen after inspecting the results:} best $(\text{method},k)$} & "
            + _cell(_posthoc(), bold=True) + r" \\")
body.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
write("tab_selection", "\n".join(body))

print("\nAll tables regenerated from raw CSVs.")
