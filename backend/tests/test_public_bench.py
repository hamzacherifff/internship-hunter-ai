"""Public benchmark: labelling rules, leakage control, split, end-to-end run."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from hunter_ai.evaluation.public_bench import (
    family,
    gain,
    load_corpus,
    load_personas,
    manifest_lines,
    mask_title,
    report,
    run,
    split_of,
)
from hunter_ai.matching.recommend import JobPosting


def test_family_rules_and_gains() -> None:
    assert family("Quantitative Researcher Intern") == "quant"
    assert family("Machine Learning Engineer") == "ml"
    assert family("Data Scientist, Ads") == "ml"
    assert family("Senior Data Engineer") == "data"
    assert family("Backend Engineer (Go)") == "software"
    assert family("Product Designer") == "product"
    assert family("Account Executive") == "other"
    assert gain("ml", "ml") == 2 and gain("data", "ml") == 1 and gain("software", "ml") == 0


def test_title_is_masked_everywhere() -> None:
    job = JobPosting("1", "Data Engineer", "Acme", "As a data engineer you will build pipelines.")
    seen = mask_title(job)
    assert seen.title == "" and "data engineer" not in seen.text().lower()


def test_split_is_stable_and_roughly_one_fifth() -> None:
    ids = [f"greenhouse:x:{i}" for i in range(2000)]
    assert [split_of(i) for i in ids] == [split_of(i) for i in ids]
    share = sum(split_of(i) == "tune" for i in ids) / len(ids)
    assert 0.17 < share < 0.23


class FakeEmbedder:
    name = "fake"

    def embed(self, texts: Sequence[str], kind: str) -> list[list[float]]:
        # 2-d "meaning": (pipelines/sql, everything else)
        return [[1.0, 0.0] if "sql" in t.lower() else [0.0, 1.0] for t in texts]


def test_run_end_to_end_and_report() -> None:
    jobs = []
    for i in range(40):
        if i % 2:
            jobs.append(JobPosting(f"j{i}", "Data Engineer", "A", "Build SQL pipelines with dbt."))
        else:
            jobs.append(JobPosting(f"j{i}", "Account Executive", "B", "Sell to customers."))
    personas = load_personas(
        [{"name": "Data", "target": "data", "summary": "SQL pipelines", "skills": ["SQL"]}]
    )
    result = run(jobs, personas, split="test", embedder=FakeEmbedder(), runs=50)
    assert result.postings == sum(split_of(j.id) == "test" for j in jobs)
    metrics = result.personas[0].metrics
    assert metrics["bm25"]["AUC"].value == 1.0  # trivially separable corpus
    assert "embedding (mean pooling)" in metrics
    text = report(result, "")
    assert "machine proxy labels" in text and "| bm25 |" in text
    assert all('"family"' in line for line in manifest_lines(jobs))


def test_corpus_round_trip_with_unicode_line_separators(tmp_path: Path) -> None:
    # Regression: U+2028 inside a description broke the corpus loader (splitlines).
    job = JobPosting("j1", "Intern", "Acme", "Line one\u2028line two\u2029end", "Paris", "FR")
    path = tmp_path / "corpus.jsonl"
    path.write_text(json.dumps(job.__dict__, ensure_ascii=False) + "\n", encoding="utf-8")
    assert load_corpus(path) == [job]


def test_results_do_not_depend_on_corpus_order() -> None:
    # Regression: ties were broken by input order, which follows companies in the corpus.
    jobs = [JobPosting(f"j{i}", "Data Engineer", "A", "Build SQL pipelines.") for i in range(30)]
    jobs += [JobPosting(f"k{i}", "Account Executive", "B", "Build SQL reports.") for i in range(30)]
    personas = load_personas([{"name": "D", "target": "data", "summary": "SQL", "skills": ["SQL"]}])
    a = run(jobs, personas, runs=20).personas[0].metrics
    b = run(list(reversed(jobs)), personas, runs=20).personas[0].metrics
    assert a["skill_overlap"]["NDCG@10"].value == b["skill_overlap"]["NDCG@10"].value
