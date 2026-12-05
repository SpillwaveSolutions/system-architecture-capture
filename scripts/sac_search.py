#!/usr/bin/env python3
"""Search over SAC knowledge concepts: BM25 with an identifier field, plus best-section reads.

Ranking (measured in the second-brain retrieval lab, see docs/retrieval-lab.md):

- BM25 (k1 1.5, b 0.75) over title, description, tags and body, with light
  suffix stemming and stop words removed.
- A second BM25 field of code identifiers, added to the base score: class and
  function names, FOO_BAR constants and their values, and dotted packages, each
  indexed whole and split into words ("ChapterGenerator" matches "chapter
  generator"; "aggregate_responses" matches the name and its words).
- Ties break by path, so results are stable across engines.

Pages captured from test files (``test_code: true``) are skipped unless the
query mentions tests. Candidates are concepts containing at least one query word (ripgrep prefilter
when available, else a scan). Collection statistics come from that candidate
set, so the rg and scan engines give the same scores.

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
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sac_common import (  # noqa: E402
    is_concept_rel,
    iter_concepts,
    parse_frontmatter,
    resolve_knowledge_root,
    rg_list_files,
)

STOP = set(
    """a an and are as at be by can do does for from how i in is it of on or
the this to what when where which who why with we our you your should""".split()
)

SECTION_CHARS = 2000

# Lab levers (off until measured): weight of the keyword BM25 field, and the
# multi-keyword boost (score x (1 + COORD_WEIGHT * share of query words present)).
import os as _os

KEYWORD_WEIGHT = float(_os.environ.get("SAC_KEYWORD_WEIGHT", "0") or 0)
COORD_WEIGHT = float(_os.environ.get("SAC_COORD_WEIGHT", "0") or 0)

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


# Keyword field: literal values a reader names in plain words ("Claude Code",
# "copy", "registry.yaml", "--symlink", "anthropic") rather than identifiers.
_STR_LIT = re.compile(r"""(?<![A-Za-z0-9_])(?:'([^'\n]{2,80})'|"([^"\n]{2,80})")""")
_FLAG = re.compile(r"(?<![\w-])--?[a-z][a-z0-9-]{1,30}")
_IMPORT = re.compile(r"^\s*(?:from\s+([A-Za-z_][\w.]*)\s+import|import\s+([A-Za-z_][\w.]*))", re.M)
_ENV = re.compile(r"""(?:environ(?:\.get)?\s*[\[(]\s*|getenv\s*\(\s*)['"]([A-Z][A-Z0-9_]+)['"]""")
FACET_KEYS = ("type", "language", "technology", "vendor", "system", "service", "environment",
              "platform", "ecosystem", "owners", "source_path")


def _stem(t: str) -> str:
    for suf in ("ing", "ies", "ed", "es", "s"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)] + ("y" if suf == "ies" else "")
    return t


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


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


def keyword_tokens(text: str, fm: dict | None = None) -> list[str]:
    """Literal keywords: short string literals (names, paths, modes, file names),
    CLI flags, imported packages, env var names, and frontmatter facets. Each is
    indexed whole and as its words, so several keywords can be combined."""
    out: list[str] = []

    def add(val: str) -> None:
        val = val.strip().lower()
        if not val or len(val) > 80:
            return
        out.append(val)
        words = [t for t in re.findall(r"[a-z0-9]+", val) if t not in STOP and len(t) > 1]
        if len(words) > 1 or (words and words[0] != val):
            out.extend(_stem(w) for w in words)

    for a, b in _STR_LIT.findall(text):
        lit = a or b
        if len(lit.split()) <= 6 and not lit.startswith(("%", "{", "\\")):
            add(lit)
    for f in _FLAG.findall(text):
        add(f)
    for a, b in _IMPORT.findall(text):
        add((a or b).split(".")[0])
    for e in _ENV.findall(text):
        add(e)
    for k in FACET_KEYS if fm else ():
        v = fm.get(k)
        for x in (v if isinstance(v, list) else [v] if v else []):
            add(str(x))
    return out


def _coord(query_words: list[str], doc_words: set[str]) -> float:
    """Share of distinct query words the document contains (Lucene's coord)."""
    qs = set(query_words)
    return len(qs & doc_words) / len(qs) if qs else 0.0


class BM25:
    def __init__(self, corpus: dict[str, list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs = corpus
        self.k1, self.b = k1, b
        self.avgdl = sum(len(t) for t in corpus.values()) / max(1, len(corpus))
        df = Counter(t for toks in corpus.values() for t in set(toks))
        n = len(corpus)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.tf = {p: Counter(toks) for p, toks in corpus.items()}

    def score(self, q: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for p, tf in self.tf.items():
            dl = len(self.docs[p]) or 1
            s = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
                    )
            out[p] = s
        return out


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
    """Words used to prefilter candidates: stemmed query words and identifier parts."""
    terms = tokenize(query) + [t for t in ident_tokens(query) if "." not in t]
    return list(dict.fromkeys(t for t in terms if len(t) > 1))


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
    keywords: float | None = None,
    coord: float | None = None,
) -> dict:
    keywords = KEYWORD_WEIGHT if keywords is None else keywords
    coord = COORD_WEIGHT if coord is None else coord
    terms = _query_terms(query)
    engine = "scan"
    files: list[Path] | None = None
    if not terms:
        return {"query": query, "count": 0, "engine": engine, "results": []}
    if use_rg is not False:
        # One alternation pattern: rg_list_files ANDs separate patterns, we want any word.
        hits = rg_list_files(bundle, ["|".join(re.escape(t) for t in terms)], ignore_case=True)
        if hits is not None:
            engine = "rg"
            # rg_list_files returns resolved paths. Filter them as strings against
            # the concept rules; never materialize iter_concepts() or call
            # Path.resolve() per file on this path. Resolve the bundle ONCE, and
            # rebuild each hit under the caller's `bundle`.
            bundle_root = bundle.resolve()
            files = []
            for p in hits:
                try:
                    rel = p.relative_to(bundle_root).as_posix()
                except ValueError:
                    continue
                if is_concept_rel(rel):
                    files.append(bundle / rel)
    if files is None:
        files = iter_concepts(bundle)

    # Pages scanned from test files compete with the code they test and carry no
    # code body; leave them out unless the query is about tests.
    want_tests = any(t.startswith("test") for t in tokenize(query))
    docs: dict[str, tuple[dict, str, str]] = {}
    for p in sorted(files, key=lambda x: x.as_posix()):
        text = p.read_text(encoding="utf-8")
        low = text.lower()
        if not any(t in low for t in terms):
            continue
        fm, body = parse_frontmatter(text)
        rel = p.relative_to(bundle).as_posix()
        if rel.split("/", 1)[0] in AUDIT_DIRS:
            continue
        if not want_tests and fm.get("test_code") is True:
            continue
        docs[rel] = (fm, body, text)

    if not docs:
        return {"query": query, "count": 0, "engine": engine, "results": []}

    base = BM25({r: tokenize(_summary_text(fm) + "\n" + body) for r, (fm, body, _t) in docs.items()})
    ident = BM25({r: ident_tokens(_summary_text(fm) + "\n" + body + " " + r) for r, (fm, body, _t) in docs.items()})
    q = tokenize(query)
    qi = ident_tokens(query) + q
    scores = base.score(q)
    for r, v in ident.score(qi).items():
        scores[r] = scores.get(r, 0.0) + v
    if keywords:
        kw = BM25({r: keyword_tokens(body, fm) for r, (fm, body, _t) in docs.items()})
        for r, v in kw.score(keyword_tokens(query) + q).items():
            scores[r] = scores.get(r, 0.0) + keywords * v
    if coord:
        for r, (fm, body, _t) in docs.items():
            words = set(tokenize(_summary_text(fm) + "\n" + body)) | set(ident_tokens(body + " " + r))
            scores[r] = scores.get(r, 0.0) * (1 + coord * _coord(q, words))

    scores = _collapse_stubs(bundle, docs, scores)
    ranked = sorted((r for r, s in scores.items() if s > 0), key=lambda r: (-scores[r], r))
    results = []
    for r in ranked[: max(limit, summaries if sections else 0)]:
        fm, body, text = docs[r]
        low = text.lower()
        idx = low.find(terms[0])
        snip = body.strip().replace("\n", " ")
        if idx >= 0:
            start = max(0, idx - 40)
            snip = text[start : start + 160].replace("\n", " ")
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
            keywords=keywords,
            coord=coord,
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
    bodies: dict[str, str], order: list[str], query: str, n: int, exclude: set[str],
    *, keywords: float = 0.0, coord: float = 0.0,
) -> list[dict]:
    """Score every section of the given bodies against the query; return the best n."""
    pool: dict[str, tuple[str, int, str]] = {}
    for path in order:
        for i, sec in enumerate(split_sections(bodies[path])):
            key = f"{path}#{i}"
            if key in exclude or not sec.strip():
                continue
            pool[key] = (path, i, sec)
    if not pool:
        return []
    bm = BM25({k: tokenize(v[2]) + ident_tokens(v[2]) for k, v in pool.items()})
    q = tokenize(query)
    sc = bm.score(q + ident_tokens(query))
    if keywords:
        kw = BM25({k: keyword_tokens(v[2]) for k, v in pool.items()})
        for k, v in kw.score(keyword_tokens(query) + q).items():
            sc[k] = sc.get(k, 0.0) + keywords * v
    if coord:
        for k, v in pool.items():
            words = set(tokenize(v[2])) | set(ident_tokens(v[2]))
            sc[k] = sc.get(k, 0.0) * (1 + coord * _coord(q, words))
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
    bundle = resolve_knowledge_root(Path(args.repo).resolve(), args.bundle)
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
