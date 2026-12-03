"""Skill extraction from a closed taxonomy (canonical name -> aliases).

A skill is recognised only when one of its aliases appears as a whole word. Ambiguous names
get a dedicated case-sensitive pattern: "C" does not match "C-level" or "Series C", "R" does
not match "R&D", "Go" does not match "let's go", "Tableau" does not match "tableau de bord".

The taxonomy is deliberately limited to data, AI, finance and software: an unknown skill is
ignored rather than guessed. Extend `TAXONOMY` to cover other fields.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache

from hunter_ai.matching.text import TOKEN, fold

TAXONOMY: dict[str, tuple[str, ...]] = {
    # Programming languages
    "Python": ("python",),
    "SQL": ("sql", "postgresql", "postgres", "mysql", "t-sql", "pl/sql"),
    "Java": ("java",),
    "Scala": ("scala",),
    "R": (),
    "C": (),
    "C++": ("c++",),
    "C#": ("c#",),
    "JavaScript": ("javascript",),
    "TypeScript": ("typescript",),
    "Go": ("golang",),
    "Rust": ("rust",),
    "Julia": ("julia",),
    "MATLAB": ("matlab",),
    "VBA": ("VBA",),
    "Bash": ("bash", "shell scripting"),
    # Data / ML
    "pandas": ("pandas",),
    "NumPy": ("numpy",),
    "scikit-learn": ("scikit-learn", "sklearn", "scikit learn"),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow", "keras"),
    "XGBoost": ("xgboost",),
    "LightGBM": ("lightgbm",),
    "Spark": ("spark", "pyspark"),
    "Hadoop": ("hadoop",),
    "Kafka": ("kafka",),
    "Airflow": ("airflow",),
    "dbt": ("dbt",),
    "Snowflake": ("snowflake",),
    "BigQuery": ("bigquery",),
    "Databricks": ("databricks",),
    "Power BI": ("power bi", "powerbi"),
    "Tableau": (),
    "Excel": ("excel",),
    "Machine Learning": ("machine learning", "apprentissage automatique"),
    "Deep Learning": ("deep learning", "apprentissage profond"),
    "NLP": ("NLP", "natural language processing", "traitement du langage"),
    "Computer Vision": ("computer vision", "vision par ordinateur"),
    "LLM": ("LLM", "LLMs", "large language model", "large language models"),
    "RAG": ("RAG", "retrieval-augmented generation", "retrieval augmented generation"),
    "Statistics": ("statistics", "statistiques", "statistical"),
    "Time Series": ("time series", "séries temporelles", "series temporelles", "forecasting"),
    "ETL": ("ETL", "ELT", "data pipeline", "data pipelines"),
    # Software / infrastructure
    "Git": ("git", "github", "gitlab"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"),
    "AWS": ("AWS", "amazon web services"),
    "GCP": ("GCP", "google cloud"),
    "Azure": ("azure",),
    "Linux": ("linux",),
    "REST API": ("rest api", "rest apis", "api rest", "fastapi", "flask"),
    "CI/CD": ("CI/CD", "continuous integration"),
    "React": ("react.js", "reactjs"),
    # Finance
    "Quantitative Finance": ("quantitative finance", "finance quantitative", "quant"),
    "Risk Management": ("risk management", "gestion des risques", "market risk", "credit risk"),
    "Derivatives Pricing": ("derivatives", "options pricing", "produits dérivés"),
    "Portfolio Management": ("portfolio management", "gestion de portefeuille", "asset management"),
}

# Skills whose name is also a common word or a single letter: dedicated pattern, exact case.
SPECIAL: dict[str, re.Pattern[str]] = {
    "R": re.compile(r"(?<![\w+#'’&/-])R(?![\w+#'’&/-])"),
    "C": re.compile(r"(?<!Series )(?<![\w+#'’&/-])C(?![\w+#'’&/]|-(?:level|suite))"),
    "Tableau": re.compile(r"\bTableau\b(?! de bord)"),
    "React": re.compile(r"\bReact\b"),
    # "Go" only in a list of technologies ("Go, Rust", "Python/Go", "Go and Java").
    "Go": re.compile(
        r"(?<![\w'’])Go(?=\s*(?:[,/)]|\band\b|\bor\b|\bprogramming\b|\blanguage\b|$))"
        r"|(?<=[,/(])\s*Go\b"
    ),
}

_ALIAS_TO_CANONICAL = {
    alias.casefold(): name
    for name, aliases in TAXONOMY.items()
    for alias in (name, *aliases)
    if not (len(alias) <= 2 and alias.isupper())  # "R", "C": exact case only
}


def canonical(skill: str) -> str:
    """Canonical name of a skill typed by a user ("sklearn" -> "scikit-learn").

    An unknown skill keeps its name: it still belongs to the user, but will never be
    "found" in a posting."""
    stripped = skill.strip()
    if stripped in TAXONOMY:
        return stripped
    return _ALIAS_TO_CANONICAL.get(stripped.casefold(), stripped)


# Lowercase aliases are matched as word n-grams: the text is tokenised ONCE, then each alias
# is a set lookup. One regex per alias cost ~35 ms per long posting; this costs ~7 ms.
# Acronyms ("NLP", "AWS") keep one combined exact-case regex: "aws" in lowercase is not the
# acronym, and "RAG" is not "rag".
MAX_NGRAM = 4


def _alias_tokens(alias: str) -> tuple[str, ...]:
    return tuple(TOKEN.findall(fold(alias)))


@lru_cache(maxsize=64)
def _index(
    taxonomy_items: tuple[tuple[str, tuple[str, ...]], ...],
) -> tuple[dict[tuple[str, ...], str], re.Pattern[str] | None, dict[str, str]]:
    """(n-gram -> skill, combined acronym regex, acronym -> skill)."""
    by_ngram: dict[tuple[str, ...], str] = {}
    acronyms: dict[str, str] = {}
    for name, aliases in taxonomy_items:
        for alias in aliases if name in SPECIAL else (name, *aliases):
            if alias.isupper():
                acronyms[alias] = name
            elif (toks := _alias_tokens(alias)) and len(toks) <= MAX_NGRAM:
                by_ngram.setdefault(toks, name)
    pattern = None
    if acronyms:
        alternatives = "|".join(re.escape(a) for a in sorted(acronyms, key=len, reverse=True))
        pattern = re.compile(rf"(?<![\w+#])(?:{alternatives})(?![\w+#])")
    return by_ngram, pattern, acronyms


def extract_skills(text: str, taxonomy: dict[str, tuple[str, ...]] = TAXONOMY) -> list[str]:
    """Taxonomy skills mentioned in the text, in taxonomy order."""
    if taxonomy is TAXONOMY:  # the common case: cached by text (postings repeat per request)
        return list(_extract_default(text))
    return _extract(text, taxonomy)


@lru_cache(maxsize=8192)
def _extract_default(text: str) -> tuple[str, ...]:
    return tuple(_extract(text, TAXONOMY))


def _extract(text: str, taxonomy: dict[str, tuple[str, ...]]) -> list[str]:
    by_ngram, acronym_re, acronyms = _index(tuple(taxonomy.items()))
    tokens = TOKEN.findall(fold(text))
    found: set[str] = set()
    for n in range(1, MAX_NGRAM + 1):
        for i in range(len(tokens) - n + 1):
            if (name := by_ngram.get(tuple(tokens[i : i + n]))) is not None:
                found.add(name)
    if acronym_re is not None:
        found.update(acronyms[m] for m in acronym_re.findall(text))
    found.update(
        name for name, pattern in SPECIAL.items() if name in taxonomy and pattern.search(text)
    )
    return [name for name in taxonomy if name in found]


def normalize_skills(skills: Iterable[str]) -> list[str]:
    """Canonical names, deduplicated, order preserved."""
    seen: dict[str, None] = {}
    for s in skills:
        seen.setdefault(canonical(s), None)
    return list(seen)
