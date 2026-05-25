"""
Shared keyword-extraction utility for evidence gatherers.

Lifted from the first Phase 2 gatherer (confluence_prior_work) once a second
gatherer (feedback_reader) needed the same heuristic. Keep this small —
gatherers with domain-specific stopwords can extend the base set rather
than forking the module.
"""

import re


# Common English stopwords + PM-doc filler we don't want to query on.
# Calibrated against PRD 925892662 in Phase 2. The PM-doc filler group
# is what distinguishes this from a generic English stopword list — these
# are high-frequency words in PRD scope statements that carry zero
# domain signal at Auris (e.g. "researching", "platforms", "boundaries").
BASE_STOPWORDS = {
    # English
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "for", "to",
    "of", "in", "on", "at", "by", "with", "without", "from", "into", "onto",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "doing", "this", "that", "these", "those", "it",
    "its", "as", "we", "our", "us", "you", "your", "they", "them", "their",
    "can", "will", "would", "should", "could", "may", "might", "must",
    "not", "no", "so", "such", "than", "very", "more", "less", "most",
    "all", "any", "some", "each", "every", "other", "another",
    "how", "when", "where", "why", "what", "which", "who", "whom",
    "about", "around", "between", "across", "through", "during", "after",
    "before", "above", "below", "under", "over",
    # PM-doc filler — appears in nearly every PRD scope statement without
    # adding domain signal. Calibrated by hand.
    "prd", "problem", "objective", "scope", "research", "discovery",
    "context", "background", "summary", "overview", "researching",
    "teams", "team", "experience", "internal", "external", "comparable",
    "industry", "norms", "specifically", "generating", "boundaries",
    "tooling", "adoption", "friction", "platforms", "handoffs", "features",
    "examining", "exploring", "understanding", "evaluating",
}

KEYWORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")


def stem(word: str) -> str:
    """Strip trailing 's' so 'briefs' matches 'brief'. Pragmatic v1 stemmer."""
    return word.rstrip("s") if len(word) > 3 else word


def extract_keywords(
    text: str,
    max_keywords: int = 8,
    extra_stopwords: set[str] | None = None,
) -> list[str]:
    """Lowercase, drop stopwords, take the first N distinct meaningful tokens.

    `extra_stopwords` lets a specific gatherer add domain-specific filler
    (e.g., jira_searcher might want to drop "ticket", "issue", "bug").
    """
    stopwords = BASE_STOPWORDS | (extra_stopwords or set())
    seen: set[str] = set()
    out: list[str] = []
    for match in KEYWORD_PATTERN.findall(text or ""):
        token = match.lower()
        if token in stopwords or token in seen:
            continue
        seen.add(token)
        out.append(token)
        if len(out) >= max_keywords:
            break
    return out
