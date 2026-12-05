# Code retrieval: what the retrieval lab measured

SAC 0.6.0 ships a code-retrieval core that the second-brain retrieval lab
measured before it was built into the plugin (planning-board #315, #344).
This page records what changed, how it was measured, and what was left out.

## What ships in 0.6.0

| Part | Where | What it does |
|---|---|---|
| Module pages with code | `sac_scan_code_structure.py`, `sac_capture.py` | Each Python module page now carries its docstring, `## Constants` (UPPER_CASE names with values), `## Code` (the module source, capped at 60,000 characters), and `## Used by (other modules)`. |
| Two-level Used-by | same | For each public name: which functions in other modules use it, then `then reached from:` the callers of those. Answers "what breaks if I change X". |
| BM25 + identifier search | `sac_search.py` | BM25 (k1 1.5, b 0.75, light stemming, stop words removed) over title, description, tags and body, plus a second BM25 field of identifiers: class and function names, `FOO_BAR` constants and their values, dotted packages, each indexed whole and split into words. |
| Best-section reads | `sac_search.py --sections N` | Splits the top `--summaries` hits at `def`/`class` lines and headings (about 2,000 characters each) and returns the N best sections. `--exclude path#i` skips sections already read. |
| Reader loop | `agents/architecture-retriever.md` | Read 8 summaries + 6 sections. If that is not enough, up to 3 identifier searches per round (`--sections 2 --summaries 4`), at most 2 rounds. |
| Code-safe scrubbing | `sac_common.scrub_code` | The prose secret rule redacts any `token = <8+ chars>`, which erased ordinary code (`skill_info = resolve(...)`, `git@github.com:` URLs). Code now redacts generic secret names only when the value is a string literal (an UPPER_CASE literal is an env var name and is kept), plus every vendor key shape (sk-, ghp_, AKIA, private keys, Bearer). Emails are redacted; `git@host` is not. |
| Stub and test handling | `sac_search.py` | Class / Function / Method stub pages hold only a name and a path. A stub hit is credited to its module page. Pages captured from test files (`test_code: true`) are skipped unless the query mentions tests. Write-event audit records are never results. |

Python only for code bodies and Used-by. Other languages keep their 0.5.x
pages. `--no-code-bodies` on the scanner turns the new sections off.

## How it was measured

**Loop rules.** One change at a time against a fixed score; stop after three
non-improvements or at 100%; held-out questions are never used for tuning;
the judge is separate from the builder; winners are confirmed with three
repeats because single runs vary by about 0.03.

**Question sets.** Facts written from the source before any run, each tied to
the files that prove it:

- book-gen @ d908b38: 41 facts (29 tuning, 12 held out).
- skilz-cli @ a6df487 (public): 38 facts (26 tuning, 12 held out, split with
  seed 20261205). This second code base was only used to check that the
  winners generalise.

**Scoring.** Haiku (claude-haiku-5-5) answers from what retrieval returns. A
separate Sonnet (claude-sonnet-5-5) judge compares each answer with the gold
answer without seeing the setup or the context: correct 1, partial 0.5,
wrong 0. The Sonnet judge agreed with hand labels 97% of the time; a keyword
check only 84%. Recall@5 (is a gold source file in the top 5) is reported
separately and never mixed into the judged score. All runs went through
Claude Code (headless CLI); no paid API calls.

## Results

Lab stand-in builder (same levers, built outside the plugin), skilz-cli, 3
runs each:

| Setup | Tuning | Held out |
|---|---|---|
| Base: BM25 + sections, no reader | 0.705 | 0.653 |
| Core (identifier field, symbol sections, two-level Used-by, reader x2) | 0.878 | 0.889 |
| Core + book-gen extras (config facts, env vars, hierarchy, registries) | 0.846 | 0.903 |

The core carried the whole gain; the extras did not beat it on the second
code base, so they stay out of the default.

**This release, measured on the plugin's own output.** `sac_capture.py` on
skilz-cli plus the repo's Markdown docs through `sac_ingest_wiki.py`, searched
with `sac_search.py --sections`, same reader loop, answer model and judge:

| Setup | Tuning (26 q) | Held out (12 q) | Retrieved tokens | Model input / q | Answer cost / q |
|---|---|---|---|---|---|
| **0.5.7 as shipped** (substring search, stub pages, same reader loop; 1 run) | 0.308 | 0.250 | 4.8-5.2k | 20-22k | $0.0042-0.0046 |
| **0.6.0** (3 runs each) | 0.827, 0.808, 0.885 = **0.840** | 0.958, 0.958, 0.917 = **0.944** | 6.4-7.4k | 26-30k | $0.0037-0.0063 (mean $0.0046) |

Recall@5 (a gold source file in the top 5): 0.5.7 0.00 on both splits (its
top hits were docs, stubs and audit records); 0.6.0 0.73 tuning, 0.67 held out.

Notes on these numbers:

- Answer cost is the Haiku answer plus reader rounds, judge excluded. The
  Sonnet judge adds about $0.008 per question. Prices used: Haiku $0.10 /
  $0.50 and Sonnet $2 / $10 per million tokens (input / output).
- 0.6.0 is above the lab stand-in on held out (0.944 vs 0.889) and a little
  below it on tuning (0.840 vs 0.878). Run-to-run spread is about 0.08, so
  the two are level; the plugin keeps the lab's gain.
- Three wiring problems showed up only in the plugin and were fixed before
  the judged runs: per-method stub pages and test pages outranked the module
  pages that hold the code (BM25 favours short pages), write-event audit
  records echoed page titles, and the prose secret rule erased ordinary code
  lines. The test-page problem was first seen on a held-out question while
  debugging retrieval; the fix (skip test pages) mirrors the lab brain, which
  never contained tests, and no setting was tuned on held-out scores.
- Remaining misses: sk02, sk08, sk17, sk31, sk34 (tuning) and sk19 (held out).
  Several tuning misses are answered in repo docs rather than code.

## Not shipped, and why

- **Book-gen extras** (config facts, env vars, class hierarchy, registries,
  path-word section scoring): helped book-gen, not skilz-cli. Kept as a lab
  preset.
- **Lazy reader** (call the reader only after an abstention): cut answer cost
  68% but held-out accuracy fell from 0.958 to 0.833; Haiku answers wrongly
  instead of abstaining, so the reader never fires.
- **doc2query phrases** and **one extra graph hop by default**: no gain, or a
  loss in recall for more tokens.

## Look at next

- Code bodies and Used-by for TypeScript, Java and Go.
- Env-var detection that follows dict lookups (`os.environ[...]` through a
  mapping), which the book-gen extra missed on skilz-cli.
- A cheaper reader: the answer side is about 25-30k model input tokens per
  question, mostly the reader rounds.
