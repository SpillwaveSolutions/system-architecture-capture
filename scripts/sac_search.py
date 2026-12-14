#!/usr/bin/env python3
"""Search over SAC knowledge concepts: BM25 with an identifier field, plus best-section reads.

Ranking (measured in the second-brain retrieval lab, see docs/retrieval-lab.md):

- BM25 (k1 1.5, b 0.75) over title, description, tags and body, with
  Porter2 stemming (``okf_stem.py``, same stemmer on index and query) and
  English stop words removed. Matching is on whole word
  tokens, never substrings: "if" does not match "verified", "log" does not
  match "catalog".
- Frontmatter other than title, description and tags is never scored. Trust,
  provenance and lifecycle keys (``generated``, ``verified``, ``status``...)
  are metadata, so an OKF migration cannot reorder results.
- Collection statistics (document count, document frequency, average length)
  come from the whole bundle, not from a per-query candidate pool, so a
  page's score for a word does not depend on which other words the query
  holds.
- A second BM25 field of code identifiers, added to the base score: class and
  function names, FOO_BAR constants and their values, and dotted packages, each
  indexed whole and split into words ("ChapterGenerator" matches "chapter
  generator"; "aggregate_responses" matches the name and its words).
- Ties break by path, so results are stable across engines.

Pages captured from test files (``test_code: true``) are skipped, and left
out of the collection statistics, unless the query mentions tests (so there
are two fixed statistic sets, with and without test pages). Title words count
``TITLE_WEIGHT`` times. The rg engine only lists the bundle's
Markdown files (``rg --files``); it no longer prefilters by content, because
a substring prefilter changed the statistics (SAC#57). Both engines read the
same files and give the same scores.

``--sections N`` adds progressive disclosure: the bodies of the top
``--summaries`` hits are split at def/class lines and headings (about 2,000
characters per section), every section is scored against the query, and the
best N sections are returned. An agent reads those instead of whole pages.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import okf_stem  # noqa: E402
from sac_common import (  # noqa: E402
    find_rg,
    is_concept_rel,
    iter_concepts,
    parse_frontmatter,
    resolve_knowledge_root,
)

# English stop words (the common NLTK list plus question words). Whole-word
# tokens only, so removing them never hides a longer word that contains one.
STOP = frozenset(
    """a about above after again against all am an and any are aren as at be because
been before being below between both but by can cannot could couldn did didn do does
doesn doing don down during each few for from further had hadn has hasn have haven
having he her here hers herself him himself his how i if in into is isn it its itself
just ll me more most my myself no nor not now of off on once only or other ought our
ours ourselves out over own re same shan she should shouldn so some such than that the
their theirs them themselves then there these they this those through to too under
until up ve very was wasn we were weren what when where which while who whom why will
with won would wouldn you your yours yourself yourselves""".split()
)

SECTION_CHARS = 2000

# Write-event audit records are provenance, not knowledge; they echo concept titles.
AUDIT_DIRS = {"write-events"}

# Code-symbol stubs (one page per class, function, method) hold a name and a path.
# Their module page holds the code, constants and Used-by lines, so a stub hit is
# credited to its module (the retrieval lab measured module pages).
STUB_TYPES = {"Class", "Function", "Method"}

_IDENT = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+"  # dotted: foo.bar.baz
    r"|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"  # FOO_BAR
    r"|[a-z][a-z0-9]*(?:_[a-z0-9]+)+"  # snake_case
    r"|_[A-Za-z0-9_]+"  # _private
    r"|[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+"  # CamelCase
    r"|[a-z]+(?:[A-Z][a-z0-9]*)+"  # camelCase
)
_CONST_VAL = re.compile(r"\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\s*[:=]\s*([^\s,;)]+)")
_SECTION_START = re.compile(r"^(?=(?:async def |def |class |    (?:async )?def |#{1,3} ))", re.M)


def _stem(t: str) -> str:
    """Porter2 stem (``okf_stem``). Index and query both call this, so
    "table"/"tables" and "create"/"created" land on one token."""
    return okf_stem.stem(t)


# A ticket-style reference (IF-123, PR-123, JIRA-42) is one token, matched whole.
# Its letter part can be a stop word ("if"), so it is taken out before the word
# split; otherwise IF-123 shrinks to "123" and PR-123 or "if 123 rows" match it.
_REF = re.compile(r"(?<![A-Za-z0-9_.-])[A-Za-z][A-Za-z0-9]{0,15}-\d+(?![A-Za-z0-9_-])")


def tokenize(text: str) -> list[str]:
    refs = [m.group(0).lower() for m in _REF.finditer(text)]
    rest = _REF.sub(" ", text).lower()
    return refs + [_stem(t) for t in re.findall(r"[a-z0-9]+", rest) if t not in STOP and len(t) > 1]


def _split_ident(ident: str) -> list[str]:
    parts: list[str] = []
    for seg in re.split(r"[._]+", ident):
        parts += re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z0-9]+|[A-Z]+", seg)
    return [p.lower() for p in parts if p]


def ident_tokens(text: str) -> list[str]:
    out: list[str] = []
    for m in _IDENT.finditer(text):
        ident = m.group(0).strip("._")
        if not ident:
            continue
        out.append(ident.lower())
        segs = ident.split(".")
        if len(segs) > 1:
            out += [".".join(segs[:i]).lower() for i in range(2, len(segs))]
            out += [x.lower() for x in segs]
        out += [_stem(t) for t in _split_ident(ident) if t not in STOP and len(t) > 1]
    for _name, val in _CONST_VAL.findall(text):
        out.append(val.strip("'\"").lower())
    return out


class BM25:
    """Okapi BM25. Statistics come from ``corpus`` unless ``stats`` (a
    ``(n_docs, df, avgdl)`` triple from a larger collection) is given, which
    lets a subset (sections of the top pages) be scored against whole-bundle
    statistics."""

    def __init__(
        self,
        corpus: dict[str, list[str]],
        k1: float = 1.5,
        b: float = 0.75,
        stats: tuple[int, Counter, float] | None = None,
    ):
        self.docs = corpus
        self.k1, self.b = k1, b
        if stats is None:
            stats = corpus_stats(corpus.values())
        n, df, self.avgdl = stats
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.tf = {p: Counter(toks) for p, toks in corpus.items()}

    def score(self, q: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        qset = [t for t in q if t in self.idf]  # repeats kept: query term frequency
        for p, tf in self.tf.items():
            dl = len(self.docs[p]) or 1
            s = 0.0
            for t in qset:
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
                    )
            out[p] = s
        return out


def corpus_stats(docs) -> tuple[int, Counter, float]:
    """(document count, document frequency, average length) of token lists."""
    docs = list(docs)
    df: Counter = Counter(t for toks in docs for t in set(toks))
    return len(docs), df, (sum(len(t) for t in docs) / max(1, len(docs))) or 1.0


def split_sections(body: str, cap: int = SECTION_CHARS) -> list[str]:
    """Split a body at def/class lines and headings, packing pieces up to `cap` chars."""
    if not cap or len(body) <= cap:
        return [body]
    out: list[str] = []
    cur = ""
    for piece in _SECTION_START.split(body):
        if not piece.strip():
            continue
        if cur and len(cur) + len(piece) > cap:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n\n{piece}" if cur else piece
    if cur:
        out.append(cur)
    return out


def _query_terms(query: str) -> list[str]:
    """Whole-word query tokens: stemmed words and identifier parts, stop words removed."""
    terms = tokenize(query) + [t for t in ident_tokens(query) if "." not in t]
    return list(dict.fromkeys(t for t in terms if len(t) > 1))


def _rg_concepts(bundle: Path) -> list[Path] | None:
    """Concept files listed by ``rg --files`` (no content read, no per-file
    resolve), or None when rg is unavailable."""
    rg = find_rg()
    if not rg:
        return None
    try:
        proc = subprocess.run(
            [rg, "--files", "--no-messages", "--glob", "*.md", "--glob", "*.markdown", str(bundle)],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode not in (0, 1):
        return None
    root = str(bundle)
    out: list[Path] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith(root):
            continue
        rel = line[len(root):].lstrip("/\\")
        if is_concept_rel(rel) and ".sac" not in rel.split("/"):
            out.append(bundle / rel)
    return out


# A title hit counts this many times in the base field (#406 lab score, L1).
TITLE_WEIGHT = 3


def _summary_text(fm: dict) -> str:
    tags = fm.get("tags") or []
    if not isinstance(tags, list):
        tags = [tags]
    return " ".join(
        str(x) for x in [fm.get("title") or "", fm.get("description") or "", " ".join(map(str, tags))]
    )


def search(
    bundle: Path,
    query: str,
    *,
    limit: int = 20,
    use_rg: bool | None = None,
    sections: int = 0,
    summaries: int = 8,
    exclude: set[str] | None = None,
) -> dict:
    terms = _query_terms(query)
    engine = "scan"
    if not terms:
        return {"query": query, "count": 0, "engine": engine, "results": []}
    files: list[Path] | None = None
    if use_rg is not False:
        files = _rg_concepts(bundle)
        if files is not None:
            engine = "rg"
    if files is None:
        files = iter_concepts(bundle)

    # Every concept page enters the collection statistics. Pages scanned from
    # test files compete with the code they test and carry no code body; they
    # are left out of the ranking unless the query is about tests.
    want_tests = any(t.startswith("test") for t in tokenize(query))
    docs: dict[str, tuple[dict, str, str]] = {}
    for p in sorted(files, key=lambda x: x.as_posix()):
        rel = p.relative_to(bundle).as_posix()
        if rel.split("/", 1)[0] in AUDIT_DIRS:
            continue
        text = p.read_text(encoding="utf-8")
        fm, body = parse_frontmatter(text)
        docs[rel] = (fm, body, text)

    if not docs:
        return {"query": query, "count": 0, "engine": engine, "results": []}

    # Test pages leave both the ranking and the statistics unless the query is
    # about tests: counted in the statistics they inflated common words and
    # lengths and let long wiki pages beat the short module page (#406 lab
    # score, L1). The title is counted TITLE_WEIGHT times, as a page named for
    # a word is the best evidence for it.
    if not want_tests:
        docs = {r: v for r, v in docs.items() if v[0].get("test_code") is not True}
        if not docs:
            return {"query": query, "count": 0, "engine": engine, "results": []}
    base_toks = {
        r: tokenize(str(fm.get("title") or "")) * (TITLE_WEIGHT - 1) + tokenize(_summary_text(fm) + "\n" + body)
        for r, (fm, body, _t) in docs.items()
    }
    ident_toks = {r: ident_tokens(_summary_text(fm) + "\n" + body + " " + r) for r, (fm, body, _t) in docs.items()}
    base = BM25(base_toks)
    ident = BM25(ident_toks)
    # Porter2 folds different words into one stem ("coding", "code"); a stem is
    # counted once per query so a folded pair does not weigh twice (#406 lab
    # score, L6).
    q = list(dict.fromkeys(tokenize(query)))
    qi = list(dict.fromkeys(ident_tokens(query) + q))
    scores = base.score(q)
    for r, v in ident.score(qi).items():
        scores[r] = scores.get(r, 0.0) + v

    scores = _collapse_stubs(bundle, docs, scores)
    ranked = sorted((r for r, s in scores.items() if s > 0), key=lambda r: (-scores[r], r))
    results = []
    word_re = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in terms) + r")", re.I)
    for r in ranked[: max(limit, summaries if sections else 0)]:
        fm, body, text = docs[r]
        m = word_re.search(body)
        snip = body.strip().replace("\n", " ")
        if m:
            start = max(0, m.start() - 40)
            snip = body[start : start + 160].replace("\n", " ")
        results.append({
            "path": r,
            "title": fm.get("title") or Path(r).stem,
            "type": fm.get("type"),
            "description": fm.get("description") or "",
            "score": round(scores[r], 4),
            "snippet": snip[:200],
        })

    out: dict = {"query": query, "count": 0, "engine": engine, "results": results[:limit]}
    if sections:
        out["sections"] = best_sections(
            {x["path"]: docs[x["path"]][1] for x in results[:summaries]},
            [x["path"] for x in results[:summaries]],
            query,
            sections,
            exclude or set(),
            stats=corpus_stats(base_toks[r] + ident_toks[r] for r in base_toks),
        )
        out["summaries"] = [
            {k: x[k] for k in ("path", "title", "type", "description")} for x in results[:summaries]
        ]
    out["count"] = len(out["results"])
    return out


def _module_of(bundle: Path, rel: str, fm: dict, depth: int = 0) -> str | None:
    """Module page a code-symbol stub belongs to (method -> class -> module)."""
    for link in fm.get("links") or []:
        if not isinstance(link, dict):
            continue
        tgt = str(link.get("target") or "").lstrip("/")
        if link.get("rel") == "declared_in" and tgt.startswith("modules/"):
            return tgt
        if link.get("rel") == "has_method" and depth == 0 and tgt.startswith("classes/"):
            path = bundle / tgt
            if path.is_file():
                cfm, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
                return _module_of(bundle, tgt, cfm, depth + 1)
    return None


def _collapse_stubs(bundle: Path, docs: dict, scores: dict[str, float]) -> dict[str, float]:
    out: dict[str, float] = {}
    for rel, sc in scores.items():
        fm = docs[rel][0]
        target = rel
        if fm.get("type") in STUB_TYPES:
            mod = _module_of(bundle, rel, fm)
            if mod and (bundle / mod).is_file():
                target = mod
                if mod not in docs:
                    text = (bundle / mod).read_text(encoding="utf-8")
                    mfm, mbody = parse_frontmatter(text)
                    docs[mod] = (mfm, mbody, text)
        out[target] = max(out.get(target, 0.0), sc)
    return out


def best_sections(
    bodies: dict[str, str],
    order: list[str],
    query: str,
    n: int,
    exclude: set[str],
    stats: tuple[int, Counter, float] | None = None,
) -> list[dict]:
    """Score every section of the given bodies against the query; return the best n.

    ``stats`` are whole-bundle page statistics over the same token space; with
    them a word's weight does not depend on which pages made the top list."""
    pool: dict[str, tuple[str, int, str]] = {}
    for path in order:
        for i, sec in enumerate(split_sections(bodies[path])):
            key = f"{path}#{i}"
            if key in exclude or not sec.strip():
                continue
            pool[key] = (path, i, sec)
    if not pool:
        return []
    toks = {k: tokenize(v[2]) + ident_tokens(v[2]) for k, v in pool.items()}
    if stats is not None:
        # Page-level df and N, section-level length normalisation.
        n_docs, df, _avg = stats
        stats = (n_docs, df, sum(len(t) for t in toks.values()) / max(1, len(toks)) or 1.0)
    bm = BM25(toks, stats=stats)
    sc = bm.score(tokenize(query) + ident_tokens(query))
    rank = {p: r for r, p in enumerate(order)}
    best = sorted(pool, key=lambda k: (-sc.get(k, 0.0), rank[pool[k][0]], pool[k][1]))[:n]
    best.sort(key=lambda k: (rank[pool[k][0]], pool[k][1]))
    return [
        {"id": k, "path": pool[k][0], "section": pool[k][1], "score": round(sc.get(k, 0.0), 4), "text": pool[k][2]}
        for k in best
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Search SAC knowledge")
    p.add_argument("query")
    p.add_argument("--repo", default=".")
    p.add_argument("--bundle", default=None)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--sections", type=int, default=0,
                   help="also return the N best sections from the top --summaries hits")
    p.add_argument("--summaries", type=int, default=8,
                   help="hits whose bodies are split into sections (with --sections)")
    p.add_argument("--exclude", action="append", default=[],
                   help="section id (path#i) already read; repeatable")
    p.add_argument("--json", action="store_true")
    p.add_argument("--rg", action="store_true")
    p.add_argument("--no-rg", action="store_true")
    args = p.parse_args(argv)
    bundle = resolve_knowledge_root(Path(args.repo).resolve(), args.bundle, strict=True)
    if not (bundle.is_dir() and (bundle / "index.md").is_file()):
        print(f"error: bundle not found: {bundle} (no index.md). Pass --bundle; "
              "search never falls back to another folder.", file=sys.stderr)
        return 1
    if args.rg and args.no_rg:
        print("error: --rg and --no-rg are mutually exclusive", file=sys.stderr)
        return 2
    use_rg: bool | None
    if args.no_rg:
        use_rg = False
    elif args.rg:
        use_rg = True
    else:
        use_rg = None
    result = search(
        bundle, args.query, limit=args.limit, use_rg=use_rg,
        sections=args.sections, summaries=args.summaries, exclude=set(args.exclude),
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{result['count']} hit(s) for {args.query!r}")
        for r in result["results"]:
            print(f"  [{r['score']:7.3f}] {str(r['type']):20} {r['title']}")
            print(f"         {r['path']}")
        for s in result.get("sections", []):
            print(f"\n--- {s['id']} (score {s['score']})\n{s['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
