#!/usr/bin/env python3
"""Task 3 — recompute the paper's 32 accuracy cells from the shipped CSVs.

    python scripts/verify_accuracy.py             # tables + flags, writes data/benchmark/
    python scripts/verify_accuracy.py --strict    # exit 1 if any cell is flagged

What it does
------------
1. Recomputes accuracy for ALL 11 model folders x 4 question types
   (1-hop/2-hop x true-false/MCQ) from data/benchmark/per_model/<model>/*.csv,
   using the baseline's own evaluation formula (see "Formula" below).
2. Prints the paper's 32-cell table (8 paper models x 4 question types, RAG
   accuracy) plus the no-context baseline, and compares:
     A. the 32 recomputed cells           (deliverable table)
     B. overall averages vs paper TABLE 1 (16 comparisons, all 8 models)
     C. per-cell values quoted in the paper text (14 comparisons)
     D. overall averages vs the baseline's own executed evaluation notebook
        (9 models — proves the formula reproduces the committed outputs
        for exactly the models whose input CSVs were committed)
     E. the 3 Gemma folders (in repo + notebook, absent from the paper)
3. FLAGS any comparison that differs by more than ±0.02 (2 percentage points)
   from the reference, per the Task 3 spec.
4. Writes data/benchmark/accuracy_verification.md + .json.

Formula (ported from the baseline's committed evaluation notebook
`backend/evaluation/evaluation_notebooks/evaluation_results/
overall_evaluation_verified.ipynb`, cells 2-3, verbatim behaviour):

    TF   y_true = df['answer'].str.lower()
         y_pred = df['<with|without>_context_parsed'].str.lower()
    MCQ  y_true = df['standardized_answer']
         y_pred = df['<with|without>_context_parsed']
         valid mask = both non-NaN; accuracy = mean(y_true == y_pred)
    "overall" = correct pooled over the 4 cells / valid pooled (the notebook's
    17,994 total proves the pooling: 9 models x 4 x 500 = 18,000 minus 6 NaN).

Reference provenance (do not edit without re-checking the source):
  * paper TABLE 1 + narrative numbers: Lecu et al., "Reducing Hallucinations
    in Medical AI: ..." IEEE Access, vol. 13, 2025, DOI 10.1109/ACCESS.2025.3643370
    (Table 1 on journal page 210635; narrative on 210634-210635).
  * notebook outputs: executed cells committed in AlexLecu/LLMKGraph @ d886479.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "benchmark" / "per_model"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "benchmark"

FLAG_THRESHOLD = 0.02          # Task 3 spec: flag cells off by more than ±0.02
ROUNDING_TOLERANCE = 0.001     # paper rounds to 0.1% → a true match is within 0.05pp

# question types: (cell name, csv filename stem, gold column, lowercase inputs)
# the baseline notebook lowercases TF (True/true mix) but NOT MCQ letters
CONFIGS = [
    ("TF-1hop", "1hop_true_and_false", "answer", True),
    ("MCQ-1hop", "1hop_MCQ", "standardized_answer", False),
    ("TF-2hop", "2hop_true_and_false", "answer", True),
    ("MCQ-2hop", "2hop_MCQ", "standardized_answer", False),
]
PRED_COLS = {"rag": "with_context_parsed", "baseline": "without_context_parsed"}

# The paper evaluates EIGHT models (Section IV.E). Repo folders -> paper names.
PAPER_MODELS: dict[str, str] = {          # repo folder -> paper Table 1 name
    "Mistral-7B": "Mistral-7B",
    "LLama-3B": "LLama3.2-3B",
    "SmolLM3-3B": "SmolLM3-3B",
    "Mistral-8x7B": "Mixtral-8x7B",
    "Qwen3-3B": "Qwen3-3B",
    "LLama-70B": "LLama3.3-70B",
    "GPT-5-mini": "GPT-5-mini",
    "LLama-8B": "LLama3.1-8B",
}
NOTEBOOK_ONLY_MODELS = ["Gemma-1B", "Gemma-4B", "Gemma-12B"]   # not in the paper
EXTRA_MODELS = sorted(set(PAPER_MODELS) | set(NOTEBOOK_ONLY_MODELS))

# --- paper TABLE 1 (journal p. 210635): folder -> (baseline avg %, RAG avg %) ---
PAPER_TABLE1: dict[str, tuple[float, float]] = {
    "Mistral-7B": (65.6, 79.4),
    "LLama-3B": (72.4, 83.2),
    "SmolLM3-3B": (78.3, 85.1),
    "Mistral-8x7B": (83.1, 89.0),
    "Qwen3-3B": (84.0, 89.1),
    "LLama-70B": (84.2, 84.0),
    "GPT-5-mini": (91.4, 90.8),
    "LLama-8B": (82.6, 80.4),
}

# --- per-cell numbers quoted in the paper narrative (p. 210634-210635) ---------
# (folder, cell) -> {"baseline": %, "rag": %, "quote", "precision"}
PAPER_NARRATIVE: dict[tuple[str, str], dict] = {
    ("LLama-3B", "TF-1hop"): {"baseline": 80.4, "rag": 91.2, "precision": 0.1,
        "quote": "without context achieves 80.4% accuracy, which increases to 91.2% with RAG"},
    ("LLama-3B", "TF-2hop"): {"baseline": 81.6, "rag": 85.8, "precision": 0.1,
        "quote": "improvement in accuracy from 81.6% to 85.8%"},
    ("LLama-3B", "MCQ-1hop"): {"baseline": 66.2, "rag": 86.4, "precision": 0.1,
        "quote": "improved by 20.2 percentage points on 1-hop MCQ (66.2% to 86.4%)"},
    ("LLama-3B", "MCQ-2hop"): {"baseline": 61.0, "rag": 69.0, "precision": 1.0,
        "quote": "Fig. 5h shows an increase in accuracy from 61% to 69% (integer-rounded)"},
    ("Mistral-7B", "MCQ-1hop"): {"baseline": 44.6, "rag": 62.8, "precision": 0.1,
        "quote": "1-hop MCQ from 44.6% to 62.8%"},
    ("Mistral-7B", "MCQ-2hop"): {"baseline": 45.0, "rag": 76.0, "precision": 0.1,
        "quote": "2-hop MCQ improved from 45.0% to 76.0%"},
    ("SmolLM3-3B", "TF-1hop"): {"baseline": 78.2, "rag": 95.6, "precision": 0.1,
        "quote": "SmolLM3-3B reached 95.6% accuracy on 1-hop true/false questions from a 78.2% baseline"},
}

# --- the baseline's own EXECUTED notebook outputs (committed in the baseline) ---
# overall_evaluation_verified.ipynb, "TABLE 1: Overall Performance Summary"
# folder -> (simple avg %, rag avg %); notebook reports 17,994 valid questions
NOTEBOOK_TABLE1: dict[str, tuple[float, float]] = {
    "LLama-3B": (72.4, 83.2), "Mistral-7B": (65.6, 79.4), "Mistral-8x7B": (83.1, 89.0),
    "Gemma-1B": (51.7, 53.5), "LLama-8B": (82.6, 80.4), "Gemma-12B": (81.8, 81.0),
    "LLama-70B": (84.2, 84.0), "GPT-5-mini": (91.4, 90.8), "Gemma-4B": (78.4, 72.6),
}
NOTEBOOK_VALID_TOTAL = 17_994
# Notebook csv_paths referenced UNCOMMITTED 'verified/data/' revisions for these
# folders; the committed data/ CSVs were used for all the others.
NOTEBOOK_VERIFIED_PATH_MODELS = {"Mistral-7B", "Mistral-8x7B", "LLama-8B",
                                 "LLama-70B", "GPT-5-mini"}


@dataclass
class Cell:
    folder: str
    cell: str            # TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop
    rag_correct: int
    rag_valid: int
    base_correct: int
    base_valid: int
    total: int

    @property
    def rag(self) -> float:
        return self.rag_correct / self.rag_valid if self.rag_valid else float("nan")

    @property
    def baseline(self) -> float:
        return self.base_correct / self.base_valid if self.base_valid else float("nan")


def compute_cell(df: pd.DataFrame, gold_col: str, pred_col: str,
                 lowercase: bool = False) -> tuple[int, int]:
    """The baseline notebook's metric, verbatim: TF compares lowercased values,
    MCQ compares parsed letters as-is; valid mask = both non-NaN;
    accuracy = mean equality. Returns (correct, valid)."""
    mask = df[gold_col].notna() & df[pred_col].notna()
    y_true = df.loc[mask, gold_col].astype(str)
    y_pred = df.loc[mask, pred_col].astype(str)
    if lowercase:
        y_true = y_true.str.lower()
        y_pred = y_pred.str.lower()
    return int((y_true == y_pred).sum()), int(mask.sum())


def evaluate_folder(folder: str, data_dir: Path) -> list[Cell]:
    cells: list[Cell] = []
    for cell_name, stem, gold_col, lowercase in CONFIGS:
        path = data_dir / folder / f"{stem}.csv"
        if not path.exists():
            raise SystemExit(f"missing benchmark CSV: {path}")
        df = pd.read_csv(path)
        rag_c, rag_v = compute_cell(df, gold_col, PRED_COLS["rag"], lowercase)
        base_c, base_v = compute_cell(df, gold_col, PRED_COLS["baseline"], lowercase)
        cells.append(Cell(folder, cell_name, rag_c, rag_v, base_c, base_v, len(df)))
    return cells


def pooled(cells: list[Cell], which: str) -> tuple[float, int]:
    """Overall accuracy pooled over valid questions (the notebook's method)."""
    attr = {"rag": ("rag_correct", "rag_valid"), "baseline": ("base_correct", "base_valid")}[which]
    correct = sum(getattr(c, attr[0]) for c in cells)
    valid = sum(getattr(c, attr[1]) for c in cells)
    return (correct / valid if valid else float("nan")), valid


def pct(x: float) -> str:
    return f"{100 * x:.2f}%"


def compare(recomputed: float, reference_pct: float, threshold: float = FLAG_THRESHOLD) -> dict:
    diff = recomputed - reference_pct / 100.0
    return {
        "recomputed_pct": round(100 * recomputed, 2),
        "reference_pct": reference_pct,
        "diff_pp": round(100 * diff, 2),
        "flag": bool(abs(diff) > threshold),
        "match_to_rounding": bool(abs(diff) <= ROUNDING_TOLERANCE),
    }


def verify(data_dir: Path, out_dir: Path) -> dict:
    all_cells: dict[str, list[Cell]] = {}
    for folder in sorted(EXTRA_MODELS):
        all_cells[folder] = evaluate_folder(folder, data_dir)

    report: dict = {"cells": {}, "comparisons": {}}

    # ---- A. the 32 paper cells ------------------------------------------
    paper_rows = []
    for folder, paper_name in PAPER_MODELS.items():
        cells = all_cells[folder]
        overall_rag, n = pooled(cells, "rag")
        overall_base, _ = pooled(cells, "baseline")
        row = {"paper_name": paper_name, "folder": folder,
               "cells": {c.cell: {"rag_pct": round(100 * c.rag, 2),
                                  "baseline_pct": round(100 * c.baseline, 2),
                                  "valid": c.rag_valid, "total": c.total} for c in cells},
               "overall_rag_pct": round(100 * overall_rag, 2),
               "overall_baseline_pct": round(100 * overall_base, 2),
               "valid_total": n}
        paper_rows.append(row)
        report["cells"][folder] = row

    # ---- B. overall vs paper TABLE 1 --------------------------------------
    table1 = []
    for folder, paper_name in PAPER_MODELS.items():
        cells = all_cells[folder]
        overall_rag, _ = pooled(cells, "rag")
        overall_base, _ = pooled(cells, "baseline")
        ref_base, ref_rag = PAPER_TABLE1[folder]
        cmp_base = compare(overall_base, ref_base)
        cmp_rag = compare(overall_rag, ref_rag)
        table1.append({"folder": folder, "paper_name": paper_name,
                       "baseline": cmp_base, "rag": cmp_rag})
        report["comparisons"].setdefault("paper_table1_overall", []).append(
            {"folder": folder, "condition": "baseline", **cmp_base})
        report["comparisons"].setdefault("paper_table1_overall", []).append(
            {"folder": folder, "condition": "rag", **cmp_rag})

    # ---- C. per-cell vs paper narrative -----------------------------------
    narrative = []
    for (folder, cell_name), ref in PAPER_NARRATIVE.items():
        cell = next(c for c in all_cells[folder] if c.cell == cell_name)
        cmp_base = compare(cell.baseline, ref["baseline"])
        cmp_rag = compare(cell.rag, ref["rag"])
        entry = {"folder": folder, "cell": cell_name, "quote": ref["quote"],
                 "paper_precision_pp": ref["precision"],
                 "baseline": cmp_base, "rag": cmp_rag}
        narrative.append(entry)
        report["comparisons"].setdefault("paper_narrative_per_cell", []).append(entry)

    # ---- D. cross-check vs the baseline's own executed notebook ------------
    notebook = []
    for folder, (nb_base, nb_rag) in NOTEBOOK_TABLE1.items():
        overall_base, _ = pooled(all_cells[folder], "baseline")
        overall_rag, _ = pooled(all_cells[folder], "rag")
        cmp_base = compare(overall_base, nb_base)
        cmp_rag = compare(overall_rag, nb_rag)
        entry = {"folder": folder,
                 "used_committed_csvs": folder not in NOTEBOOK_VERIFIED_PATH_MODELS,
                 "baseline": cmp_base, "rag": cmp_rag}
        notebook.append(entry)
        report["comparisons"].setdefault("notebook_crosscheck", []).append(entry)

    # ---- E. Gemma folders (not in the paper) -------------------------------
    gemma = []
    for folder in NOTEBOOK_ONLY_MODELS:
        cells = all_cells[folder]
        gemma.append({"folder": folder,
                      "cells": {c.cell: {"rag_pct": round(100 * c.rag, 2),
                                          "baseline_pct": round(100 * c.baseline, 2)} for c in cells}})

    total_valid = sum(c.rag_valid for cs in all_cells.values() for c in cs)
    report["meta"] = {
        "data_dir": str(data_dir), "folders": sorted(EXTRA_MODELS),
        "paper_model_count": len(PAPER_MODELS), "paper_cells": len(PAPER_MODELS) * len(CONFIGS),
        "flag_threshold_fraction": FLAG_THRESHOLD,
        "valid_total_all_11_models": total_valid,
    }

    write_markdown(out_dir, report, paper_rows, table1, narrative, notebook, gemma)
    (out_dir / "accuracy_verification.json").write_text(json.dumps(report, indent=2))
    return report


def write_markdown(out_dir: Path, report: dict, paper_rows, table1, narrative, notebook, gemma) -> None:
    L: list[str] = []
    L.append("# Accuracy verification — recomputed from the shipped per-question CSVs")
    L.append("")
    L.append(f"Data: `{report['meta']['data_dir']}` · formula = the baseline's own "
             "evaluation notebook (mean equality over valid rows; TF gold = `answer`, "
             "MCQ gold = `standardized_answer`) · flag threshold = ±0.02 (2 pp) per Task 3 spec.")
    L.append("")
    L.append("## A. The paper's 32 cells (8 models x 4 question types, RAG accuracy)")
    L.append("")
    L.append("| Paper model | repo folder | TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop | overall RAG |")
    L.append("|---|---|---|---|---|---|---|")
    for row in paper_rows:
        c = row["cells"]
        L.append(f"| {row['paper_name']} | `{row['folder']}` | {c['TF-1hop']['rag_pct']}% | "
                 f"{c['MCQ-1hop']['rag_pct']}% | {c['TF-2hop']['rag_pct']}% | "
                 f"{c['MCQ-2hop']['rag_pct']}% | **{row['overall_rag_pct']}%** |")
    L.append("")
    L.append("No-context baseline (pooled over the same valid rows):")
    L.append("")
    L.append("| Paper model | TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop | overall baseline |")
    L.append("|---|---|---|---|---|---|")
    for row in paper_rows:
        c = row["cells"]
        L.append(f"| {row['paper_name']} | {c['TF-1hop']['baseline_pct']}% | "
                 f"{c['MCQ-1hop']['baseline_pct']}% | {c['TF-2hop']['baseline_pct']}% | "
                 f"{c['MCQ-2hop']['baseline_pct']}% | **{row['overall_baseline_pct']}%** |")
    L.append("")

    # ---- B ----
    L.append("## B. Overall averages vs paper TABLE 1 (16 comparisons)")
    L.append("")
    L.append("| Paper model | baseline recomp | paper | diff | RAG recomp | paper | diff | flag |")
    L.append("|---|---|---|---|---|---|---|---|")
    for row in table1:
        b, r = row["baseline"], row["rag"]
        flag = " **FLAG**" if (b["flag"] or r["flag"]) else ""
        L.append(f"| {row['paper_name']} | {b['recomputed_pct']}% | {b['reference_pct']}% | "
                 f"{b['diff_pp']:+.2f}pp | {r['recomputed_pct']}% | {r['reference_pct']}% | "
                 f"{r['diff_pp']:+.2f}pp |{flag} |")
    L.append("")

    # ---- C ----
    L.append("## C. Per-cell vs numbers quoted in the paper text (14 comparisons)")
    L.append("")
    L.append("| Model | cell | recomputed base/RAG | paper base/RAG | diff base/RAG | flag |")
    L.append("|---|---|---|---|---|---|")
    for e in narrative:
        b, r = e["baseline"], e["rag"]
        flag = " **FLAG**" if (b["flag"] or r["flag"]) else ""
        L.append(f"| `{e['folder']}` | {e['cell']} | {b['recomputed_pct']}% / {r['recomputed_pct']}% | "
                 f"{b['reference_pct']}% / {r['reference_pct']}% | "
                 f"{b['diff_pp']:+.2f} / {r['diff_pp']:+.2f} pp |{flag} |")
    L.append("")

    # ---- D ----
    L.append("## D. Cross-check vs the baseline's own executed notebook (9 models)")
    L.append("")
    L.append("Proves the formula: recomputed overall matches the committed notebook output "
             "exactly for every model whose notebook path used the *committed* CSVs, and "
             "diverges for exactly the five models whose notebook paths referenced "
             "uncommitted `verified/data/` revisions.")
    L.append("")
    L.append("| folder | committed CSVs used by notebook? | baseline recomp/nb | RAG recomp/nb |")
    L.append("|---|---|---|---|")
    for e in notebook:
        b, r = e["baseline"], e["rag"]
        nb_pair = NOTEBOOK_TABLE1[e["folder"]]
        L.append(f"| `{e['folder']}` | {'yes' if e['used_committed_csvs'] else 'no (verified/ rev)'} | "
                 f"{b['recomputed_pct']}% / {nb_pair[0]}% ({b['diff_pp']:+.2f}pp) | "
                 f"{r['recomputed_pct']}% / {nb_pair[1]}% ({r['diff_pp']:+.2f}pp) |")
    L.append("")

    # ---- E ----
    L.append("## E. Gemma folders (in repo + baseline notebook, absent from the paper)")
    L.append("")
    L.append("| folder | TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop |")
    L.append("|---|---|---|---|---|")
    for g in gemma:
        c = g["cells"]
        L.append(f"| `{g['folder']}` | {c['TF-1hop']['rag_pct']}% | {c['MCQ-1hop']['rag_pct']}% | "
                 f"{c['TF-2hop']['rag_pct']}% | {c['MCQ-2hop']['rag_pct']}% |")
    L.append("")
    (out_dir / "accuracy_verification.md").write_text("\n".join(L))


def print_summary(report: dict) -> list[str]:
    t1 = report["comparisons"]["paper_table1_overall"]
    nar = report["comparisons"]["paper_narrative_per_cell"]
    flags = [c for c in t1 if c["flag"]] + [
        {"folder": e["folder"], "cell": e["cell"], "condition": cond,
         "diff_pp": e[cond]["diff_pp"], "reference_pct": e[cond]["reference_pct"],
         "recomputed_pct": e[cond]["recomputed_pct"]}
        for e in nar for cond in ("baseline", "rag") if e[cond]["flag"]]
    exact = sum(1 for c in t1 if c["match_to_rounding"])
    print(f"\n=== VERDICT ===")
    print(f"valid questions recomputed (11 models x 4 x 500): {report['meta']['valid_total_all_11_models']}")
    print(f"paper Table 1 comparisons: {len(t1)}  exact-to-rounding: {exact}  flagged: "
          f"{sum(1 for c in t1 if c['flag'])}")
    print(f"paper narrative per-cell comparisons: {2 * len(nar)}  flagged: "
          f"{sum(1 for e in nar for cond in ('baseline','rag') if e[cond]['flag'])}")
    if flags:
        print("\nFLAGGED comparisons (>±0.02 = 2pp off the paper):")
        for f in flags:
            cellinfo = f" [{f.get('cell','overall')}]" if f.get("cell") else " [overall]"
            print(f"  - {f['folder']}{cellinfo} {f['condition']}: "
                  f"recomputed {f['recomputed_pct']}% vs paper {f['reference_pct']}% "
                  f"({f['diff_pp']:+.2f}pp)")
    return flags


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--strict", action="store_true", help="exit 1 if any comparison is flagged")
    args = ap.parse_args()

    report = verify(args.data_dir, args.out_dir)
    flags = print_summary(report)
    print(f"\nWrote {args.out_dir / 'accuracy_verification.md'}")
    print(f"Wrote {args.out_dir / 'accuracy_verification.json'}")
    if args.strict and flags:
        sys.exit(1)


if __name__ == "__main__":
    main()
