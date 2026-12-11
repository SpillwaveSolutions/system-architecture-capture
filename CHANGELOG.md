# Changelog

## Unreleased

Stemming fix (stacked on the SAC#57 search fix). What changes for you:

- **Real stemming.** The old suffix chopper stripped "es" before "s" and
  never restored a final "e", so "table"/"tables", "class"/"classes",
  "process"/"processes", "create"/"created" and "source"/"sources" were
  different tokens and never matched each other (13 of 15 common pairs
  split). Search now uses Porter2 (Snowball English) from the new
  stdlib-only `scripts/okf_stem.py`, on both the index side and the query
  side. Identifiers are still indexed whole; only their word parts are
  stemmed.

### Methodology

- `okf_stem.py` matches snowballstemmer 2.2.0 on all 42,646 words of
  snowball-data's english/voc.txt. The same file (sha256 8ec784f0) ships in
  SAC, PKC, RKC and DEKC.
- Three new tests fail on the base branch and pass here (inflected forms
  share a token, identifier word parts stem, a search for "table" finds a
  page that says "tables"). "if", "ie" and "tif" still match nothing in
  pages that say "notify" and "diff".
- Ranking changes, so this needs a retrieval-lab score (one lever, SAC read)
  and a Tech Council review before merge.

Search fix (SAC#57, planning-board #406). What changes for you:

- **Whole words only.** `sac_search.py` matched query words as raw substrings
  against the whole file, so "if" matched every page through `verified:` and
  "log" matched "catalog". Matching now uses whole word tokens.
- **Stop words.** The common English stop words (if, but, its, has, not,
  ...) are dropped from queries and pages.
- **Frontmatter is not content.** Only title, description and tags are scored.
  Trust and lifecycle keys cannot reorder results, so an OKF migration that
  only rewrites them leaves every search unchanged.
- **Whole-bundle BM25 statistics.** Document counts, document frequencies and
  average lengths come from every concept page, not from a per-query
  candidate pool. Section ranking (`--sections`) uses the same page
  statistics. The rg engine now only lists files (`rg --files`).

### Methodology

- Two new tests fail on 0.7.0 and pass here: the old and new trust shapes
  give identical results and scores, and a page's score does not change when
  the query adds a word that matches other pages.
- Results from the retrieval lab tuning before this fix were measured on the
  old pre-filter. They are being re-measured under planning-board #406 before
  any tuned default changes.

## 0.7.0 — 2026-12-08

OKF v0.3 release. What changes for you:

- **YAML-safe frontmatter.** Values that YAML would misread are quoted.
- **Trust tiers.** `write_concept` writes `generated: {by, at}` and
  `verified` events instead of booleans.
- **OKF v0.3 validator in CI.** CI runs OKF's own v0.3 conformance check
  against a baseline.

### Methodology

- **One-pass migration, tested on heavy legacy fixtures.** Second Brain
  Core's `okf_migrate.py` does every OKF v0.3 repair in one pass. Its suite
  (more than 270 tests) runs it on fixtures that carry the legacy spellings found in real
  brains.
- **Retrieval checked before and after.** Each apply runs the real recall and
  the trust tier for every concept before and after the rewrite. If the
  rewrite breaks recall, the run rolls back and keeps the old bytes.
- **13 Tech Council review rounds.** Three reviewer seats (Grok, Codex, and
  Claude Opus) graded the migration in each round. The final round passed at
  79/100 with no reproduced blockers.
- **A live repair of one private brain.** The migration ran on a
  2,535-file private brain: it rewrote 2,293 files and held 242 for a later
  fix. Retrieval did not change, and a second run found 0 changes.
- **Derived ranking measured before release.** The retrieval lab ran
  `OKF_RANK=derived` on the #315 KPIs. Recall and tokens were identical to
  the default ranking, so derived ranking ships off.

### Changed

- **YAML-safe quoting (planning-board #363).** Frontmatter values that YAML
  would misread are quoted on write.
- **Trust shapes in `write_concept` (planning-board #365).** The booleans
  that capture scripts pass become `generated: {by, at}` and `verified`
  events.
- **OKF v0.3 validator in CI (planning-board #367).** CI runs OKF's own v0.3
  conformance check against a baseline. File mode honors the baseline.

## 0.6.0 — 2026-12-05

Code retrieval core from the second-brain retrieval lab (planning-board #344).
On frozen questions about a code base the lab never tuned on (skilz-cli),
judged answer accuracy goes from **0.25 to 0.944** on held-out questions and
from **0.31 to 0.84** on tuning questions. Full method and numbers:
[docs/retrieval-lab.md](docs/retrieval-lab.md).

### Added

- **Python module pages carry the code.** `sac_scan_code_structure.py` adds
  the module docstring, UPPER_CASE constants with values, the module source
  (capped at 60,000 characters) and two-level "Used by" back-references (who
  uses each public name in other modules, then who reaches those callers).
  `sac_capture.py` writes them as `## Constants`, `## Code` and
  `## Used by (other modules)`, and uses the docstring as the description and
  symbol names as tags. `--no-code-bodies` turns this off. Python only.
- **`sac_search.py` ranks with BM25 plus an identifier field.** Stemmed BM25
  over title, description, tags and body, plus a second BM25 field of
  identifiers (names, `FOO_BAR` constants and values, dotted packages, whole
  and split into words).
- **Best-section reads.** `--sections N --summaries M` returns the N best
  sections (split at `def`/`class` lines and headings, about 2,000
  characters) from the top M hits; `--exclude path#i` skips sections already
  read.
- **Reader loop** in `architecture-retriever`: 8 summaries and 6 sections,
  then up to 2 rounds of at most 3 identifier searches.
- `sac_common.scrub_code`: a code-safe secret scrubber (see Fixed).
- `sac_graph.iter_link_edges` reads nested `rel:` maps as typed edges, like
  project-knowledge-capture 0.10.2 and okf-plugin 0.8.4.

### Changed

- Search scores are BM25 floats, not substring counts. Class / Function /
  Method stub hits are credited to their module page. Pages captured from
  test files (new `test_code: true`) are skipped unless the query mentions
  tests. Write-event audit records are no longer search results.

### Fixed

- Code bodies are scrubbed with `scrub_code`, not the prose rule. The prose
  rule redacts any `token = <8+ chars>` and erased lines such as
  `skill_info = resolve(skill_id)` and `git@github.com:` URLs. Code now
  redacts generic secret names only when the value is a string literal
  (UPPER_CASE env var names are kept) plus every vendor key shape.

### How we measured it (methodology)

- **Loop.** One change at a time against a fixed score; stop after three
  non-improvements; held-out questions never used for tuning; the judge is
  separate from the builder; winners confirmed with three repeats.
- **Questions.** 41 facts on book-gen (where the levers were chosen) and 38
  on skilz-cli (26 tuning / 12 held out, frozen before any run, used only to
  check generalisation), each tied to the source files that prove it.
- **Scoring.** Haiku answers from retrieved context; a separate Sonnet judge
  grades against the gold answer without seeing the setup (correct 1,
  partial 0.5). Recall@5 is reported separately.
- **Before / after on this plugin's own output** (skilz-cli captured by
  `sac_capture.py`, docs via `sac_ingest_wiki.py`, same reader loop):

  | | Tuning | Held out | Retrieved tokens | Answer cost / q |
  |---|---|---|---|---|
  | 0.5.7 (1 run) | 0.308 | 0.250 | ~5k | ~$0.004 |
  | 0.6.0 (3 runs) | 0.840 | 0.944 | ~7k | ~$0.005 |

- **Not shipped:** book-gen extras (config facts, env vars, hierarchy,
  registries, path words) did not beat the core on skilz-cli; the lazy
  reader cut cost 68% but dropped held-out accuracy to 0.833; doc2query
  phrases and an extra graph hop did not help.
- **Cost.** All answering and judging ran through Claude Code on a
  subscription; no paid API runs.

## 0.5.7 — 2026-09-19

Retrieval-ladder patch: the rg search path no longer walks the bundle; fail-closed `find_rg`; stable result order. Closes [#45](https://github.com/SpillwaveSolutions/system-architecture-capture/issues/45) via [#46](https://github.com/SpillwaveSolutions/system-architecture-capture/pull/46).

### Fixed

- **`sac_search` rg path no longer walks the whole bundle.** It materialized
  `iter_concepts()` and called `Path.resolve()` per file regardless of how few
  hits rg returned — the same syscall storm PKC removed in v0.9.1. Hits are now
  filtered as strings against the concept rules (`is_concept_rel`, new in
  `sac_common`) with the bundle resolved once. Scoring and results are
  unchanged; `is_concept_path` now delegates to `is_concept_rel`.
- **`find_rg()` fails closed on an unusable override.** `SAC_RG_PATH` /
  `PKC_RG_PATH` / `OKF_RG_PATH` / `SECOND_BRAIN_RG_PATH` pointing at a missing
  or non-executable path now disables rg instead of falling through to
  `PATH` — the research-graph / PKC 0.9.5 rule, so one variable means one
  thing across plugins.
- `sac_search` breaks score ties by path, so result order is stable across
  engines.

## 0.5.6 — 2026-09-12

### Added

- Breadth-first reverse-engineering **plan** (`scripts/sac_plan.py`): repo map,
  ecosystems, ranked focus areas, per-area deep-dive checklists, suggested
  sub-agent assignment. Writes operational artifacts under the bundle
  (`.sac/re-plan.md`, `.sac/re-plan.json`, `.sac/re-plan-progress.json`).
- `sac_orchestrate.py --plan-only` and `--from-plan` / `--area` so hosts can
  pause after the plan, then fan out domain-scoped scans instead of repeating
  `full_scan` in every child. Unattended orchestrate still plans first, then
  captures only domains the plan detected.
- `sac_capture.py --domains` and `sac_materialize.py --domains` for scoped writes.
- Skill `sac-plan` / command `/sac-plan`. architecture-orchestrator and
  `sac-reverse-engineer` now teach plan → task list → parallel area walkers →
  graph-builder. Query-time `architecture-retriever` / `sac-retrieve` stay
  separate. Checklist items are marked `done` or `blocked` via `sac_plan.py mark`.
- Signal-gated **language specialists** (`java-codebase-walker` treats **Gradle
  and Maven as first-class** — spawn when either or both markers exist; mixed
  repos list both build systems — plus TypeScript, Python, Rust, and
  `other-codebase-walker`) and **IaC specialists** (Terraform, CDK, plus thin
  CloudFormation / Pulumi / Helm / Kustomize). The plan lists who to spawn; no
  Java walker without Gradle or Maven markers, no Terraform walker without
  `.tf`. Specialists enrich after the deterministic scan — they do not replace
  `sac_scan_packages.py` / `sac_scan_iac.py`.

## 0.5.5 — 2026-09-12

### Added

- Query-time **`architecture-retriever`** sub-agent and **`sac-retrieve`** skill.
  Search, scoring, pack/blast-radius, and deepen stay in the child. The parent
  spawns the retriever and consumes a retrieval card only — not hit lists or
  full pack markdown. Orthogonal fan-out to PKC `knowledge-retriever` for
  project-memory.
- `sac_pack.py --summary`: compact card-friendly stdout (bodies off, no mermaid),
  same fail-closed token budget as the full pack. JSON includes `edges` so the
  child can build the card without pasting mermaid.

## 0.5.4 — 2026-08-31

### Fixed

- Catalog refresh now renders typed YAML title scalars safely. Integer,
  boolean, and date-like titles no longer crash Markdown link escaping, and
  falsey values such as `false` and `0` retain their textual labels.
  ([#35](https://github.com/SpillwaveSolutions/system-architecture-capture/issues/35))
- The ripgrep-backed reverse index now canonicalizes both match and bundle
  paths before relativizing them. Inbound edges are no longer silently dropped
  when the same bundle is addressed through symlink aliases such as `/var` and
  `/private/var`.
  ([#36](https://github.com/SpillwaveSolutions/system-architecture-capture/issues/36))

## 0.5.3 — 2026-08-30

- **rg-backed reverse index** in `sac_pack.py`. Inbound/backlink discovery is
  O(subgraph) when `rg` is on PATH (`SAC_RG_PATH` / `PKC_RG_PATH` / `OKF_RG_PATH`);
  otherwise the previous full scan. Outbound is always parsed from the current
  file, so the graph matches `--no-rg`. `--rg` / `--no-rg` flags. Result JSON
  includes `reverse_index` (`rg` | `scan`). Never installed from a hook.

## 0.5.2 — 2026-08-30

- `sac_search.py` uses ripgrep as a candidate prefilter when `rg` is on PATH
  (`SAC_RG_PATH` / `PKC_RG_PATH` / `OKF_RG_PATH`). `--no-rg` forces a full scan.
  Ranking stays in Python. `sac_doctor.py` reports whether rg was found.

## 0.5.1 — 2026-08-24

- Noun-ownership migration guide:
  [`docs/user_guide/noun-ownership-migration.md`](docs/user_guide/noun-ownership-migration.md).

## 0.5.0 — 2026-08-24

### Changed

- **Noun ownership.** SAC types.json 1.4.0 is architecture/runtime topology
  only. PKC / DEKC / AGER / okf-plugin own their own types. Validators merge
  sibling schema packs.
- README lists all 139 SAC nouns (comma-delimited + grouped by catalog).
- Dual-owned names documented: `Package` (also PKC), `Dashboard` / `DataLake` /
  `GlossaryTerm` (also DEKC), `RateLimit` (also AGER).

## 0.4.4

- Three-host hooks: Codex + Cursor-native when Claude hooks exist.


Notable changes to **system-architecture-capture**. Newest first.

## Unreleased

- **OKF v0.3 trust shapes (planning-board #365).** `write_concept` converts
  the `verified: false` / `generated: true` booleans capture passes into
  `generated: {by, at}` (with `at` = `timestamp`, so `stable_timestamp`
  keeps reviews current) and `verified: [{by, at}]`. SAC never writes a
  `human:` event; a script's `verified: true` is a machine event by
  `sac/capture`, and a recapture never drops earlier events. New
  `trust_tier`, `is_verified` and `concept_time` helpers read both the new
  shape and a bundle migrated by the one-pass OKF v0.3 migration.
  sample-knowledge trust fields are migrated (82 files, 0 held).

### Fixed

- Re-synced `.opencode-plugin/plugin.json` (0.4.2 → 0.4.3) and the README version table, both missed by the 0.4.3 bump. The OpenCode manifest had been skipped by three consecutive releases.
- Restored the CHANGELOG intro line to directly under the title; the 0.4.3 entry had been inserted above it.
- `.claude-plugin/plugin.json` and `package.json` descriptions now list Cursor alongside the other hosts.
- README now documents the Cursor host (intro list + Multi-host table); 0.4.3 shipped `.cursor-plugin`, `docs/CURSOR.md` and `hosts/cursor/` without any README mention.

### Added

- `tools/check_consistency.py` (`npm run consistency`, wired into CI): asserts every published version site matches `package.json` and that the Rule 4 typecheck list covers `scripts/*.py`. Version sites are discovered by glob, so a new host manifest is covered the day it lands.

## 0.4.3 — 2026-08-17

- **Cursor host.** `.cursor-plugin/plugin.json` (Cursor Plugins) plus `.cursor/rules/second-brain.mdc`. Docs: `docs/CURSOR.md`. `docs/GROK_BOT.md` now covers Grok Bot spawning Cursor cloud agents.


## 0.4.2 — 2026-08-16

### Added

- ContextPack token budget matches second-brain-core 0.3.3 / PKC 0.7.2: default 1/4 of `SECOND_BRAIN_WINDOW_TOKENS` (128000 → 32000). Override with `--max-tokens` or `SECOND_BRAIN_PACK_MAX_TOKENS`.
- Pack is **fail-closed** when the rendered subgraph exceeds the budget. `--write` is skipped.
- Bodies off unless that node is the pack root. Neighbors keep title, type, path, and frontmatter `description` only.
- Node clip (`--max-nodes` / `--tiny`) is not a token budget.
- Implements part of [okf-plugin#55](https://github.com/SpillwaveSolutions/okf-plugin/issues/55).

## 0.4.1 — 2026-08-16

### Added

- Required identity on every knowledge write: `--author` or `SECOND_BRAIN_IDENTITY`.
- `write_knowledge()` stamps `author` and emits a `WriteEvent`. `write_concept` stays pure.
- Wired through capture, materialize, orchestrate, wiki/ticket ingest, C4 `--generate`, blast-radius `--write`, and link.
- Fail-closed tests. Print-only / scan paths do not require identity.

## 0.4.0 — 2026-08-15

### Added

- **Multi-host bindings + write isolation.** Root Agent Plugins 1.0 `plugin.json`, Grok Bot / Deep Agents / isolation / onboarding docs, host wrappers, vendored `scripts/brain_session.py`, and `sac-session` skill/command.
- Concurrent writers read `main` and write `brain/<actor>/<session-id>`. Close via PR against the checkout's existing remote.
- Isolation tests use fictional **lumenfield-detector** / **northstar-console** actors only.

### Changed

- Version stamps aligned to **0.4.0** across plugin manifests and marketplace metadata.
- `.codex-plugin` now references `hooks/hooks.json` explicitly.

## 0.3.1 — 2026-08-13

### Changed

- **`okf-concept-envelope.json` `truth_state`** now accepts the union of PKC/SAC
  and DEKC values so a mixed second brain validates.

## 0.3.0 — 2026-08-10


Ten fixes, all found by running this plugin alongside `project-knowledge-capture`
and `data-engineering-knowledge-capture` against a single shared bundle.

### Fixed

- **Frontmatter round-trip doubled backslash escaping.** `_fmt_scalar` escaped
  backslashes and quotes; `_scalar` stripped only the surrounding quotes. Every
  write-modify-write cycle re-escaped already-escaped text, so a script editing
  one field corrupted every quoted string in the file. Self-concealing: reading
  back with the same parser returned a value that looked correct, so the damage
  lived only in the bytes on disk. (#2)

- **A bracketed concept title dropped the catalog edge.** `[AREA] Thing` rendered
  as `[[AREA] Thing](/cat/x.md)`, which the graph reader's link regex cannot
  match — producing a *missing* edge rather than a broken one, which `validate`
  does not report. Note this half needs the matching reader change to take
  effect: escaping does not rescue a reader whose label class is `[^\]]+`. (#1)

- **`refresh_catalog_index` accepted any catalog name**, so a caller could drive
  this renderer over a sibling plugin's catalog. It now refuses catalogs this
  plugin does not declare. This alone does *not* stabilise a shared bundle — for
  a catalog two plugins both declare it passes in both. (#4)

- **`resolve_knowledge_root` fell through to `sample-knowledge/` in silence.**
  It now names the intended and actual root on stderr. This repo ships a
  `sample-knowledge/`, so a capture run inside a clone wrote there. The
  configured root still wins whenever it is usable. (#3)

- **The `PostToolUse` hook was registered and did nothing.** `sac-curate.sh`
  ended in an unconditional `exit 0`. Now implemented to match the sibling
  plugin: refresh only the catalog holding the edited file. (#8)

- **`append_log` lost concurrent updates.** Whole-file read-modify-write with no
  synchronisation — and with the hook above now firing, no longer theoretical.
  Takes an advisory `flock` on the target file itself, so no sidecar `.lock` is
  left in the bundle. `O_APPEND` is not usable: entries are inserted under
  today's heading mid-file. (#7)

- **Ticket ingest could not read Jira.** Jira nests everything but `key` under
  `fields{}`, so every ticket fell through to `str(key)` for its title and lost
  description, status, labels and type — while reporting success. Descriptions
  are ADF document trees, now flattened. A second, independent precedence bug
  discarded a flat `"status": "Done"` whenever `state` was absent. (#10)

- **Wiki ingest filed runbooks as `Design`.** `Runbook` is a registered type and
  the skill advertises runbook handling. (#9)

### Added

- **`write_concept(..., create_only=True)`.** `merge` protects frontmatter, never
  the body — correct for re-capture, and the reason a scaffolding pass re-run
  after enrichment flattens concepts back to stubs. Default behaviour unchanged
  and now pinned by a test. (#5)

- **A `"refused"` return value**, distinct from `"skipped"`. A `truth_state`
  refusal previously returned the same value as a byte-identical no-op, so a
  caller could not tell "already correct" from "your write was discarded".
  `sac_materialize` now counts and prints it. (#6)

- **`--default-type` on wiki ingest**, plus an `unclassified` count. The
  fallback type is a guess and nothing downstream could tell it apart from a
  match; type drives catalog placement, which drives what `impact` and `pack`
  return. (#9)

### Notes

- The `0.2.0` section previously sat *above* the `# Changelog` header and no
  version manifest was ever bumped to match it, so its content shipped inside
  `0.1.0`. That content is folded into the history below and this release is
  `0.3.0` to avoid reusing a version number that was already published in a
  changelog.

## 0.2.0 — diagrams & code structure (never released; shipped within 0.1.0)

- Mermaid + PlantUML diagram concepts (wireframe through ERD/C4)
- Module / Class / Method / Function reverse-engineering
- Scanners + skill sac-capture-diagrams

## 0.1.0 — 2026-08-09

- Initial System Architecture Capture plugin
- Multi-host: Claude Code, Grok, Codex, OpenCode
- Scanners: packages, containers, IaC, K8s, CI/CD, identity
- Orchestrator + capture + graph + blast radius + packs
- Wiki + ticket ingest
- Sample: Northstar Commerce architecture knowledge
- Depends on PKC + OKF conceptually
