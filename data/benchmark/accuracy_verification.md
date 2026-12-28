# Accuracy verification — recomputed from the shipped per-question CSVs

Data: `/home/z/my-project/repos/Extended-MedGraphRAG/data/benchmark/per_model` · formula = the baseline's own evaluation notebook (mean equality over valid rows; TF gold = `answer`, MCQ gold = `standardized_answer`) · flag threshold = ±0.02 (2 pp) per Task 3 spec.

## A. The paper's 32 cells (8 models x 4 question types, RAG accuracy)

| Paper model | repo folder | TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop | overall RAG |
|---|---|---|---|---|---|---|
| Mistral-7B | `Mistral-7B` | 91.8% | 62.8% | 87.8% | 79.0% | **80.35%** |
| LLama3.2-3B | `LLama-3B` | 91.2% | 86.4% | 85.8% | 69.4% | **83.2%** |
| SmolLM3-3B | `SmolLM3-3B` | 95.6% | 89.2% | 78.0% | 77.6% | **85.1%** |
| Mixtral-8x7B | `Mistral-8x7B` | 90.8% | 87.4% | 86.87% | 77.8% | **85.71%** |
| Qwen3-3B | `Qwen3-3B` | 90.6% | 91.2% | 88.8% | 85.6% | **89.05%** |
| LLama3.3-70B | `LLama-70B` | 97.6% | 94.0% | 88.0% | 82.2% | **90.45%** |
| GPT-5-mini | `GPT-5-mini` | 98.0% | 92.0% | 90.8% | 80.6% | **90.35%** |
| LLama3.1-8B | `LLama-8B` | 95.2% | 90.0% | 82.2% | 80.2% | **86.9%** |

No-context baseline (pooled over the same valid rows):

| Paper model | TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop | overall baseline |
|---|---|---|---|---|---|
| Mistral-7B | 90.6% | 44.6% | 89.8% | 61.6% | **71.65%** |
| LLama3.2-3B | 80.4% | 66.2% | 81.6% | 61.4% | **72.4%** |
| SmolLM3-3B | 78.2% | 83.8% | 75.2% | 76.0% | **78.3%** |
| Mixtral-8x7B | 89.6% | 84.2% | 81.62% | 74.6% | **82.51%** |
| Qwen3-3B | 83.8% | 85.4% | 81.4% | 85.6% | **84.05%** |
| LLama3.3-70B | 97.8% | 95.0% | 87.0% | 80.2% | **90.0%** |
| GPT-5-mini | 97.2% | 95.6% | 90.4% | 84.6% | **91.95%** |
| LLama3.1-8B | 93.4% | 86.2% | 88.4% | 81.0% | **87.25%** |

## B. Overall averages vs paper TABLE 1 (16 comparisons)

| Paper model | baseline recomp | paper | diff | RAG recomp | paper | diff | flag |
|---|---|---|---|---|---|---|---|
| Mistral-7B | 71.65% | 65.6% | +6.05pp | 80.35% | 79.4% | +0.95pp | **FLAG** |
| LLama3.2-3B | 72.4% | 72.4% | -0.00pp | 83.2% | 83.2% | -0.00pp | |
| SmolLM3-3B | 78.3% | 78.3% | +0.00pp | 85.1% | 85.1% | +0.00pp | |
| Mixtral-8x7B | 82.51% | 83.1% | -0.59pp | 85.71% | 89.0% | -3.29pp | **FLAG** |
| Qwen3-3B | 84.05% | 84.0% | +0.05pp | 89.05% | 89.1% | -0.05pp | |
| LLama3.3-70B | 90.0% | 84.2% | +5.80pp | 90.45% | 84.0% | +6.45pp | **FLAG** |
| GPT-5-mini | 91.95% | 91.4% | +0.55pp | 90.35% | 90.8% | -0.45pp | |
| LLama3.1-8B | 87.25% | 82.6% | +4.65pp | 86.9% | 80.4% | +6.50pp | **FLAG** |

## C. Per-cell vs numbers quoted in the paper text (14 comparisons)

| Model | cell | recomputed base/RAG | paper base/RAG | diff base/RAG | flag |
|---|---|---|---|---|---|
| `LLama-3B` | TF-1hop | 80.4% / 91.2% | 80.4% / 91.2% | +0.00 / +0.00 pp | |
| `LLama-3B` | TF-2hop | 81.6% / 85.8% | 81.6% / 85.8% | +0.00 / +0.00 pp | |
| `LLama-3B` | MCQ-1hop | 66.2% / 86.4% | 66.2% / 86.4% | +0.00 / -0.00 pp | |
| `LLama-3B` | MCQ-2hop | 61.4% / 69.4% | 61.0% / 69.0% | +0.40 / +0.40 pp | |
| `Mistral-7B` | MCQ-1hop | 44.6% / 62.8% | 44.6% / 62.8% | +0.00 / +0.00 pp | |
| `Mistral-7B` | MCQ-2hop | 61.6% / 79.0% | 45.0% / 76.0% | +16.60 / +3.00 pp | **FLAG** |
| `SmolLM3-3B` | TF-1hop | 78.2% / 95.6% | 78.2% / 95.6% | +0.00 / +0.00 pp | |

## D. Cross-check vs the baseline's own executed notebook (9 models)

Proves the formula: recomputed overall matches the committed notebook output exactly for every model whose notebook path used the *committed* CSVs, and diverges for exactly the five models whose notebook paths referenced uncommitted `verified/data/` revisions.

| folder | committed CSVs used by notebook? | baseline recomp/nb | RAG recomp/nb |
|---|---|---|---|
| `LLama-3B` | yes | 72.4% / 72.4% (-0.00pp) | 83.2% / 83.2% (-0.00pp) |
| `Mistral-7B` | no (verified/ rev) | 71.65% / 65.6% (+6.05pp) | 80.35% / 79.4% (+0.95pp) |
| `Mistral-8x7B` | no (verified/ rev) | 82.51% / 83.1% (-0.59pp) | 85.71% / 89.0% (-3.29pp) |
| `Gemma-1B` | yes | 51.68% / 51.7% (-0.02pp) | 53.48% / 53.5% (-0.02pp) |
| `LLama-8B` | no (verified/ rev) | 87.25% / 82.6% (+4.65pp) | 86.9% / 80.4% (+6.50pp) |
| `Gemma-12B` | yes | 81.8% / 81.8% (+0.00pp) | 81.05% / 81.0% (+0.05pp) |
| `LLama-70B` | no (verified/ rev) | 90.0% / 84.2% (+5.80pp) | 90.45% / 84.0% (+6.45pp) |
| `GPT-5-mini` | no (verified/ rev) | 91.95% / 91.4% (+0.55pp) | 90.35% / 90.8% (-0.45pp) |
| `Gemma-4B` | yes | 78.45% / 78.4% (+0.05pp) | 72.6% / 72.6% (+0.00pp) |

## E. Gemma folders (in repo + baseline notebook, absent from the paper)

| folder | TF-1hop | MCQ-1hop | TF-2hop | MCQ-2hop |
|---|---|---|---|---|
| `Gemma-1B` | 80.6% | 33.07% | 63.2% | 37.0% |
| `Gemma-4B` | 89.4% | 83.6% | 62.6% | 54.8% |
| `Gemma-12B` | 93.8% | 90.2% | 76.8% | 63.4% |
