"""Task 3 tests: verify_accuracy.py — formula correctness, reference-table
consistency, and integrity of the recomputation over the REAL shipped CSVs.

The real-data tests double as reproduction guards: if the baseline repo ever
commits the missing 'verified/data/' CSV revisions and data/ is re-synced,
the known-hazard test fails on purpose and forces a re-review of the flags.
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import verify_accuracy as va  # noqa: E402


# ---------------------------------------------------------------- formula ---

def test_compute_cell_mcq_letters_case_sensitive():
    """The baseline notebook does NOT lowercase MCQ letters: 'a' != 'A' is a miss."""
    df = pd.DataFrame({
        "standardized_answer": ["A", "B", "C", "D"],
        "with_context_parsed": ["a", "B", "D", "D"],
    })
    correct, valid = va.compute_cell(df, "standardized_answer", "with_context_parsed",
                                     lowercase=False)
    assert (correct, valid) == (2, 4)


def test_compute_cell_tf_lowercases():
    df = pd.DataFrame({
        "answer": ["True", "False", "TRUE", "false", "False"],
        "pred": ["true", "False.", "true", "False", "false"],
    })
    correct, valid = va.compute_cell(df, "answer", "pred", lowercase=True)
    # the baseline notebook lowercases but does NOT strip punctuation:
    # "False." != "false" is a miss; every other row matches case-insensitively
    assert (correct, valid) == (4, 5)


def test_real_mcq_data_is_case_uniform_so_lowering_is_irrelevant():
    """On the shipped CSVs, MCQ letters never differ in case — so the notebook's
    no-lowering MCQ metric and a lowercased variant produce identical counts.
    Guards against a future data revision silently introducing case drift."""
    for folder in va.EXTRA_MODELS:
        for cell_name, stem, gold, _ in va.CONFIGS:
            if not cell_name.startswith("MCQ"):
                continue
            df = pd.read_csv(va.DEFAULT_DATA_DIR / folder / f"{stem}.csv")
            c_plain, v = va.compute_cell(df, gold, va.PRED_COLS["rag"], lowercase=False)
            c_lower, v2 = va.compute_cell(df, gold, va.PRED_COLS["rag"], lowercase=True)
            assert (c_plain, v) == (c_lower, v2), (folder, cell_name)


def test_compute_cell_drops_nan_pairs():
    df = pd.DataFrame({
        "answer": ["A", "B", None, "A"],
        "pred": ["A", None, "B", "B"],                 # row2: pred NaN, row3: wrong
    })
    correct, valid = va.compute_cell(df, "answer", "pred", lowercase=False)
    assert (correct, valid) == (1, 2)                  # only rows 0 and 3 are valid


def test_pooled_overall_is_row_weighted():
    a = va.Cell("m", "TF-1hop", rag_correct=90, rag_valid=100, base_correct=80, base_valid=100, total=100)
    b = va.Cell("m", "TF-2hop", rag_correct=45, rag_valid=50, base_correct=30, base_valid=50, total=50)
    rag, n = va.pooled([a, b], "rag")
    base, _ = va.pooled([a, b], "baseline")
    assert (rag, n) == (135 / 150, 150)
    assert base == 110 / 150


def test_compare_flags_per_spec():
    assert va.compare(0.852, 85.0)["flag"] is False          # 0.2pp — fine
    assert va.compare(0.871, 85.0)["flag"] is True           # 2.1pp — flagged
    assert va.compare(0.832, 83.2)["match_to_rounding"] is True


# ------------------------------------------------- reference consistency ---

def test_paper_references_define_exactly_32_cells():
    assert len(va.PAPER_MODELS) == 8
    assert len(va.PAPER_MODELS) * len(va.CONFIGS) == 32
    assert len(va.EXTRA_MODELS) == 11                        # repo ships 11 folders
    assert set(va.PAPER_MODELS) | set(va.NOTEBOOK_ONLY_MODELS) == set(va.EXTRA_MODELS)


def test_all_reference_folders_exist_in_data():
    for folder in va.EXTRA_MODELS:
        for _, stem, _, _ in va.CONFIGS:
            assert (va.DEFAULT_DATA_DIR / folder / f"{stem}.csv").exists(), folder


def test_every_paper_table1_model_has_narrative_overlap_or_note():
    # the two Mistral folders and LLama-3B / SmolLM3-3B carry per-cell quotes;
    # every folder must at least appear in the paper Table 1
    assert set(va.PAPER_NARRATIVE) <= {(f, c) for f in va.PAPER_MODELS
                                       for c, _, _, _ in va.CONFIGS}


# ----------------------------------------------------- real data (shipped) ---

@pytest.fixture(scope="module")
def evaluated():
    return {folder: va.evaluate_folder(folder, va.DEFAULT_DATA_DIR)
            for folder in va.EXTRA_MODELS}


def test_real_each_csv_has_500_questions(evaluated):
    for folder, cells in evaluated.items():
        for c in cells:
            assert c.total == 500, (folder, c.cell)


def test_real_valid_total_matches_notebook_17994(evaluated):
    nine = sum(c.rag_valid for f, cs in evaluated.items()
               for c in cs if f in va.NOTEBOOK_TABLE1)
    assert nine == va.NOTEBOOK_VALID_TOTAL == 17_994
    assert sum(c.rag_valid for cs in evaluated.values() for c in cs) == 21_994


def test_real_llama3b_reproduces_every_paper_narrative_number(evaluated):
    """LLama3.2-3B's committed CSVs provably produced the paper's numbers:
    all 8 narrative values (4 cells x 2 conditions) must match within the
    precision the paper quotes (0.1pp normally, 1pp for the Fig. 5h pair)."""
    for (folder, cell_name), ref in va.PAPER_NARRATIVE.items():
        if folder != "LLama-3B":
            continue
        tol = ref["precision"] / 200  # half of the paper's last printed digit
        cell = next(c for c in evaluated[folder] if c.cell == cell_name)
        assert abs(cell.rag - ref["rag"] / 100) <= tol, cell_name
        assert abs(cell.baseline - ref["baseline"] / 100) <= tol, cell_name


@pytest.mark.parametrize("folder,pb,pr", [
    ("SmolLM3-3B", 78.3, 85.1),
    ("Qwen3-3B", 84.0, 89.1),
    ("LLama-3B", 72.4, 83.2),
])
def test_real_exact_models_match_paper_table1(evaluated, folder, pb, pr):
    """Folders whose committed CSVs provably fed the paper: overall averages
    must match Table 1 to the paper's 0.1pp rounding."""
    base, _ = va.pooled(evaluated[folder], "baseline")
    rag, _ = va.pooled(evaluated[folder], "rag")
    assert abs(base - pb / 100) <= 0.001, folder
    assert abs(rag - pr / 100) <= 0.001, folder


@pytest.mark.parametrize("folder", ["Mistral-7B", "Mistral-8x7B", "LLama-8B",
                                    "LLama-70B", "GPT-5-mini"])
def test_real_known_hazard_verified_revision_models_diverge(evaluated, folder):
    """REPRODUCTION HAZARD: the paper/notebook consumed UNCOMMITTED
    'verified/data/' CSV revisions for these five folders. The committed CSVs
    must NOT reproduce the notebook's executed numbers — if this ever starts
    passing, the data or the references changed and the flags need re-review."""
    base, _ = va.pooled(evaluated[folder], "baseline")
    rag, _ = va.pooled(evaluated[folder], "rag")
    nb_base, nb_rag = va.NOTEBOOK_TABLE1[folder]
    assert abs(base - nb_base / 100) > 0.005 or abs(rag - nb_rag / 100) > 0.005, folder


def test_real_gemma_notebook_only_models_match_notebook(evaluated):
    """The three Gemma folders are absent from the paper but present in the
    baseline's executed notebook — and their committed CSVs match it."""
    for folder in va.NOTEBOOK_ONLY_MODELS:
        base, _ = va.pooled(evaluated[folder], "baseline")
        rag, _ = va.pooled(evaluated[folder], "rag")
        nb_base, nb_rag = va.NOTEBOOK_TABLE1[folder]
        assert abs(base - nb_base / 100) <= 0.001, folder
        assert abs(rag - nb_rag / 100) <= 0.001, folder
