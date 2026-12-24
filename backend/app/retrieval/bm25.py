"""BM25 (Okapi, Lucene-style non-negative IDF) over scientific chunks."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

import numpy as np

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_/][A-Za-z0-9]+)*")
_SPLIT_RE = re.compile(r"[-_/]")

# Compact English stopword list (function words; scientific terms are kept).
STOPWORDS: frozenset[str] = frozenset(
    """
    a an the and or but if then else of to in on at for with by from as is are was were be been being
    this that these those it its we our us they their them he she his her you your i can could may might
    will would shall should must do does did done have has had not no nor so than too very also into over
    under between among such using used use via however therefore thus more most some any all each other
    both which who whom what when where how why while although because since until upon within without
    about across after against along already although always am among another any anybody anyone anything
    around become becomes became been before behind being below beside besides between beyond both cannot
    could did do does doing done down during each either else enough even ever every everyone everything
    few for further had has have having here hers herself him himself his how however i if in into is it
    its itself just least less many may me might mine more moreover most much must my myself neither never
    nevertheless next no nobody none nor not nothing now of off often on once one only onto or other others
    otherwise our ours ourselves out over own per perhaps quite rather really same several she should
    since so some somebody someone something sometimes still such than that the their theirs them
    themselves then there therefore these they this those though through thus too toward towards under
    until up upon us very was we well were what whatever when where whether which while who whoever whole
    whom whose why will with within without would yet you your yours yourself yourselves
    """.split()
)


def tokenize(text: str, *, keep_stopwords: bool = False) -> list[str]:
    """Lowercase, keep hyphenated compounds and also emit their parts."""
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text or ""):
        tok = match.group(0).lower()
        if not keep_stopwords and tok in STOPWORDS:
            continue
        tokens.append(tok)
        if _SPLIT_RE.search(tok):
            for part in _SPLIT_RE.split(tok):
                if len(part) > 1 and (keep_stopwords or part not in STOPWORDS):
                    tokens.append(part)
    return tokens


class BM25Index:
    """Okapi BM25 with Lucene IDF: ``log(1 + (N - df + 0.5) / (df + 0.5))``.

    Unlike the classic Robertson IDF this stays positive on tiny corpora
    (a 1–2 paper library), which keeps the platform well-behaved during demos
    and tests without special-casing.
    """

    def __init__(self, doc_ids: list[int], texts: list[str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.doc_ids = list(doc_ids)
        self.k1 = k1
        self.b = b
        self.n_docs = len(texts)
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.doc_tokens: list[set[str]] = []
        lengths = np.zeros(self.n_docs, dtype=np.float64)
        df: Counter[str] = Counter()
        for i, text in enumerate(texts):
            counts = Counter(tokenize(text))
            lengths[i] = sum(counts.values())
            self.doc_tokens.append(set(counts.keys()))
            for term, tf in counts.items():
                self.postings[term].append((i, tf))
            df.update(counts.keys())
        self.doc_len = lengths
        self.avgdl = float(lengths.mean()) if self.n_docs and lengths.mean() > 0 else 1.0
        self.idf = {term: math.log(1.0 + (self.n_docs - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(self.n_docs, dtype=np.float32)
        for term in set(tokenize(query)):
            idf = self.idf.get(term)
            if idf is None:
                continue
            for idx, tf in self.postings[term]:
                denom = tf + self.k1 * (1.0 - self.b + self.b * self.doc_len[idx] / self.avgdl)
                out[idx] += idf * (tf * (self.k1 + 1.0)) / denom
        return out

    def search(self, query: str, *, top_k: int = 50) -> list[tuple[int, float]]:
        """Return ``(doc_id, score)`` sorted by score for positive-scoring docs."""
        if self.n_docs == 0:
            return []
        scores = self.scores(query)
        k = min(max(top_k, 1), self.n_docs)
        order = np.argsort(-scores)[:k]
        return [(self.doc_ids[i], float(scores[i])) for i in order if scores[i] > 0]

    def matched_terms(self, query: str, doc_idx: int) -> list[str]:
        toks = self.doc_tokens[doc_idx]
        return [t for t in dict.fromkeys(tokenize(query)) if t in toks]
