# Neighbourhood Rough Sets and Granular Balls for Attribute Reduction — data and code

Reproducibility package for the survey *Neighbourhood Rough Sets and Granular Balls for Attribute Reduction: A Critical Survey of Methods, Imported Frameworks, and Evaluation Practice*
(Thanh Dai Tran, Long Giang Nguyen, Nam S. Vo).

Every number printed in the paper is derived from the CSV files in `data/` by
the scripts in `code/`. Nothing is transcribed by hand. The scripts in
`code/audit/` exist so that a reader can check that claim rather than take it
on trust.

## Layout

```
data/         raw measurements + review artefacts (the single source of truth)
code/
  experiments/  produce the raw CSVs from the UCI datasets
  analysis/     turn raw CSVs into the paper's tables and figures
  audit/        re-derive every printed number and re-resolve every citation
requirements.txt
```

The LaTeX manuscript is kept separately and is not part of this repository.
The `audit/` scripts that read the paper source (`verify_tables.py`,
`check_dois.py`, `check_authors.py`) look for it at `GRC_MANUSCRIPT`; point
that at a local checkout of the manuscript to run them.

## Quick start

```bash
pip install -r requirements.txt

# 1. Regenerate every table in the paper from the raw data
python3 code/analysis/gen_tables.py          # writes tables/*.tex in the CWD
GRC_TABLE_STYLE=springer python3 code/analysis/gen_tables.py   # sn-jnl layout

# 2. Check the paper's numbers against the raw data (needs GRC_MANUSCRIPT)
python3 code/audit/verify_tables.py          # exit 0 = every number checks out

# 3. Check every reference resolves and points at the right paper
python3 code/audit/check_dois.py             # needs network (Crossref) + GRC_MANUSCRIPT
python3 code/audit/check_authors.py          # needs network (Crossref) + GRC_MANUSCRIPT
```

`verify_tables.py` regenerates the tables into a temporary copy, diffs them
against the ones in the manuscript checkout, recomputes the inline statistics quoted in the
prose, and fails if any of them has drifted. It also asserts that claims the
paper explicitly retracted during revision have not crept back in.

`gen_tables.py` emits the same numbers in two layouts: the default Elsevier
CAS `table` (long caption, used by the `paper/` draft) and, with
`GRC_TABLE_STYLE=springer`, the compact `surveytable` wrapper with a short
caption plus a `Notes.` block (used by the Artificial Intelligence Review
submission). `verify_tables.py` picks the layout to match from the tables it
finds in `GRC_MANUSCRIPT`, so the same audit covers either manuscript. The
float-placement token likewise follows the manuscript: `pos=!htbp` for CAS,
`!htbp` for sn-jnl (`GRC_TABLE_PLACEMENT`).

## Reproducing the experiments from scratch

The raw CSVs are committed, so none of this is required to check the paper.
To regenerate them (hours, not minutes — persistence computation dominates):

```bash
cd code/experiments
python3 run_e1.py importance   # -> raw_importance.csv (rankings on 80% subsamples)
python3 run_foldwise.py --scaling fold --workers 1 --part main --out OUT
                               # -> OUT/main/down_<dataset>.csv (concatenated: raw_downstream.csv)
python3 run_foldwise.py --scaling fold --part ablation --out OUT
                               # -> OUT/ablation/down_*.csv (sensitivity analysis)
python3 run_ablation.py        # -> data/ablation/imp_*.csv (rankings, sensitivity analysis)
python3 run_structure.py       # -> raw_structure.csv
python3 run_knn_scale.py       # -> raw_knn_scale.csv   (needs raw_structure.csv)
```

Datasets are fetched by `datasets.py` from `sklearn` and the UCI repository and
capped at n ≤ 600. In every downstream run (`run_foldwise.py`) the z-score
scaling is fitted on the training part of each fold and applied to its test
part. The ranking and structure analyses have no test objects; they use the
data standardised once on the whole dataset (`datasets.py`).
`run_foldwise.py --scaling global` reproduces the earlier whole-dataset scaling
exactly; its output is kept in `data/global_scaling/` and compared with the
fold-wise results by `code/analysis/compare_scaling.py`. Use `--workers 1` when
the timing columns matter: parallel workers compete for the CPU and inflate
the recorded times. Set `GRC_DATA` to redirect where the scripts look for the CSVs.

## What is in `data/`

| File | Rows | Contents |
|---|---|---|
| `raw_importance.csv` | 4,975 | Attribute importance per (dataset, method, attribute, seed). One 80% subsample **without replacement** per seed — not a bootstrap. `pai_bound` stores (d_max+1)·range(a_j), the bound for the summed PAI score. |
| `raw_downstream.csv` | 30,100 | Top-k accuracy per (dataset, method, k, seed, fold). The scaling and the importance are both fitted inside each training fold, so no test object influences the scaling, the selection or the classifier it is evaluated with. Times come from a single-process run. |
| `ablation/` | 100 + 100 files | Sensitivity analysis: `imp_*` rankings on the 80% subsamples and `down_*` fold-wise downstream accuracy, for NRS k ∈ {3,5,7,11,15} and five PAI persistence settings. The `down_*` files were produced by parallel workers, so their time columns are not comparable and are not used. |
| `global_scaling/` | 30,100 + 100 files | The same downstream runs with the scaling fitted once on the whole dataset before splitting (the protocol of tags ≤ v2.1). Kept for the comparison in the paper's Appendix B. |
| `raw_structure.csv` | 995 | Structure-preservation metrics per (dataset, method, k). Single-shot: no seed column, no replication — the paper's tests are dataset-level for this reason. |
| `raw_knn_scale.csv` | 5,970 | `knn_overlap` and `trustworthiness` recomputed over K ∈ {3,5,10,20,30,50} on the *same* feature subsets, to test whether the metric's own scale parameter decides the verdict. |
| `literature_log.csv` | 51 | Systematic-review log. `read_level` is `abstract` for all entries; see the paper's Appendix A for what that does and does not support. |
| `fulltext_coding.csv` | 22 | Reporting-practice coding of papers read at full text. Every cell carries the quotation it rests on in the `evidence` column, so an individual judgement can be overturned without re-reading the paper. |
| `coding/failure_pattern_coding.csv` | 51 | Screening status and descriptive claim classes: 5 theoretical studies and 8 methodological adaptations. IFT + wrapper is class b, not a failure case. See `coding/CODING_METHODOLOGY.md` and `coding/FULLTEXT_EVIDENCE_REVIEW.md` for source anchors and remaining evidence limitations. |

## Known limitations

- One paper (Yao 2016, "A triarchic theory of granular computing") was
  originally logged as an included, systematically-reviewed paper, but its
  review-log fields (`relevance`, `key_claim`, `key_finding`) were lost to a
  file-write error during revision and could not be reconstructed. Rather
  than keep an incomplete row, it was removed from the 52-paper corpus and
  reclassified as one of the background/foundational references it is cited
  as in the manuscript; the corpus count was updated to 51 throughout
  (Appendix A). The citation itself remains, with a verified DOI.
- `fulltext_coding.csv` is a convenience sample limited by full-text
  availability. Thirteen of its 22 papers belong to the survey's Axis-1
  corpus; the figures generalise to Axis 1, not to Axes 2–4.
- `Adams2017persistence` (a JMLR paper with no DOI registered anywhere) was
  removed from the bibliography rather than kept unverifiable; the sentence
  citing it was rewritten to fold its content into the adjacent survey
  citation. `Zheng2021grouping` and `Zhang2022PWS` turned out to have real
  DOIs after all (Crossref's bibliographic search missed them on the first
  pass; `Zhang2022PWS`'s DOI is a DataCite/arXiv one, not indexed by
  Crossref, and is verified by a direct `doi.org` redirect instead) — both
  now carry complete author lists and correct metadata.

## Licence

`code/` is MIT-licensed (see `LICENSE`).
`data/` is licensed under CC BY 4.0 (see `DATA_LICENSE`) — cite the paper
when reusing the released measurements or the literature-review log.
The UCI datasets themselves are redistributed under their original terms;
only derived measurements are committed here.

## Citation

Citation details will be added once the paper is accepted.

```
Tran, T.D., Nguyen, L.G. and Vo, N.S. Neighbourhood Rough Sets and Granular Balls for Attribute Reduction: A Critical Survey of Methods, Imported Frameworks, and Evaluation Practice. (Manuscript.)
Code and data: https://github.com/ttdaiuneti/grc-modern-ml-survey
```
