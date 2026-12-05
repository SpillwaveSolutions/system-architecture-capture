---
name: sac-search
description: Full-text search over SAC architecture knowledge concepts.
---

# SAC Search

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sac_search.py" "kafka payment" --repo . --json
```

For parent topology questions, spawn `architecture-retriever` (`sac-retrieve`)
instead of running this in the parent. The child may call this with `--limit 5`.

## Ranking

BM25 (stemmed) over title, description, tags and body, plus a second BM25
field of code identifiers (class and function names, `FOO_BAR` constants and
their values, dotted packages), each indexed whole and split into words.
Class / Function / Method stub hits are credited to their module page, test
pages are skipped unless the query mentions tests, and write-event audit
records are never results.

## Best sections

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sac_search.py" "how is the cache key built" --repo . --sections 6 --summaries 8 --json
```

Splits the top 8 hits' bodies at `def` / `class` lines and headings (about
2,000 characters each) and returns the 6 best sections. Follow-up reads pass
`--exclude path#i` for sections already read.

