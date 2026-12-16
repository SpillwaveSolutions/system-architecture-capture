# Changelog

## Unreleased

## 0.8.0 — 2026-12-16

Search release. What changes for you:

- **Search matches whole words.** "if" no longer matches `verified:` and
  "log" no longer matches "catalog". Common stop words are dropped.
- **Plural and tense forms match.** "table" finds "tables" and "create"
  finds "created", through a stdlib-only Porter2 stemmer.
- **Ranking is steadier.** BM25 statistics come from the whole bundle, only
  title, description and tags are scored, and test pages stay out of the
  statistics unless the query is about tests.
- **Ticket references stay whole.** IF-123 is one token and no longer loses
  to PR-123.
- **A missing or wrong bundle is an error** instead of a silent fallback to
  `sample-knowledge/`.

### Methodology

- **Each merged search change was scored as its own lever** in the
  retrieval lab (planning-board #406) before merge. Stage 1 is a $0
  deterministic recall and rank run of `sac_search.py` on frozen question
  sets, main against the PR, each arm run twice with `PYTHONHASHSEED=0`.
  Verdicts are ordered INVALID > HARM > PASS > NEUTRAL > HOLD. The SAC track
  uses the frozen skilz-cli set (38 rows) and the book-gen set (59 training
  rows, plus 12 holdout rows that are reported but not scored).
- **Whole words, stop words, corpus BM25, IF-123 (SAC#58, lever L1).** It
  first scored HOLD. The cause was test pages counted in the BM25
  statistics. `acd7f29` took test pages out of the statistics and set the
  title weight to 3. Rescored, L1 is NEUTRAL (3 questions better, 2 worse).
- **Porter2 stemming (SAC#59, lever L6).** It first scored HOLD because
  folded stems counted twice. `8159eef` counts each stem once per query.
  Rescored, L6 is PASS (6 questions better, 1 worse).
- **Review.** The scoring plan and every result set went through Tech
  Council review (Grok, Codex and Claude Opus seats) over many rounds. The
  final round (9d) passed at 75/100 with 0 blockers.
- **Model spend: $0.** No LLM judge was run.

### Stemming fix (SAC#59)

Stacked on the SAC#57 search fix. What changes for you:

- **Real stemming.** The old suffix chopper stripped "es" before "s" and
  never restored a final "e", so "table"/"tables", "class"/"classes",
  "process"/"processes", "create"/"created" and "source"/"sources" were
  different tokens and never matched each other (13 of 15 common pairs
  split). Search now uses Porter2 (Snowball English) from the new
  stdlib-only `scripts/okf_stem.py`, on both the index side and the query
  side. Identifiers are still indexed whole; only their word parts are
  stemmed.
- **Each stem counts once.** Porter2 folds different words onto one stem
  ("coding" and "code" both become "code"). A query counts that stem once,
  so the folded pair does not weigh twice.

#### Methodology

- `okf_stem.py` matches snowballstemmer 2.2.0 on all 42,646 words of
  snowball-data's english/voc.txt. The same file (sha256 8ec784f0) ships in
  SAC, PKC, RKC and DEKC.
- Three new tests fail on the base branch and pass here (inflected forms
  share a token, identifier word parts stem, a search for "table" finds a
  page that says "tables"). "if", "ie" and "tif" still match nothing in
  pages that say "notify" and "diff".

### Search fix (SAC#57 issue, SAC#58 PR, planning-board #406)

What changes for you:

- **Whole words only.** `sac_search.py` matched query words as raw substrings
  against the whole file, so "if" matched every page through `verified:` and
  "log" matched "catalog". Matching now uses whole word tokens.
- **Stop words.** The common English stop words (if, but, its, has, not,
  ...) are dropped from queries and pages.
- **Frontmatter is not content.** Only title, description and tags are scored.
  Trust and lifecycle keys cannot reorder results, so an OKF migration that
  only rewrites them leaves every search unchanged.
- **Whole-bundle BM25 statistics.** Document counts, document frequencies and
  average lengths come from the bundle's concept pages, not from a
  per-query candidate pool. Section ranking (`--sections`) uses the same page
  statistics. The rg engine now only lists files (`rg --files`).
- **Ticket references stay whole.** A reference such as IF-123 is one token.
  Stop words apply only to standalone words, so "if" inside IF-123 is kept.
  A search for that ticket no longer loses to PR-123 or to "if 123 rows".
- **Test pages leave the statistics.** Pages captured from test files stay
  out of those BM25 counts, frequencies and lengths unless the query is
  about tests. A word in the title counts three times.
- **A missing or wrong bundle is an error** (`5e60b16`). Search used to fall
  back to `sample-knowledge/` when the configured root was missing, so a
  typo returned answers from sample data. It now exits 1 with "bundle not
  found", and the bundle must contain a root `index.md`.

#### Methodology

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


### Independent review verdict

Overall verdict: the December effort went well on engineering honesty, with real mechanical retrieval wins but uneven coverage. SAC 0.6.0 is the clearest win — side-by-side module recall jumped from about 6% to 100%. RKC's block-subject fix reproduced; big judged scores stay lab-only. PKC nested edges and BM25 check out; the private-brain follow-up bump is unverified. DEKC is a migration cut, grade flat at 0.915. Headline LLM-judged percentages are credible but not re-runnable from public artifacts.

Independent side-by-side review dated 2026-12-11 (deterministic proxies + in-repo
harnesses; LLM-judge scores not re-run). Full write-up also kept at
[docs/capture-plugin-release-review.md](docs/capture-plugin-release-review.md).

### Independent review analysis

#### Capture plugin release review

Review of recent SpillwaveSolutions OKF ContentPack releases for **system-architecture-capture (SAC)**, **project-knowledge-capture (PKC)**, **research-knowledge-capture (RKC)**, and **data-engineering-knowledge-capture (DEKC)**, plus **okf-plugin** where shared methodology / eval harness ties in.

Primary evidence: tagged releases, `CHANGELOG.md`, GitHub release bodies, in-repo eval docs/tests, and **side-by-side empirical runs** on a cloud VM (2026-12-11). No Anthropic API key was available, so LLM-judge answer-accuracy numbers from the "second-brain retrieval lab" could **not** be re-scored; deterministic proxies and in-repo harnesses were run instead.

##### Shared release wave (OKF v0.3)

| Plugin | Latest tag | Tag SHA (short) | Published (America/Chicago) | Theme |
|--------|------------|-----------------|-----------------------------|--------|
| okf-plugin | v0.9.0 | `8aeb498` | 2026-12-08 11:11 CT | Trust tiers, body edge mirrors, derived rank opt-in |
| PKC | v0.12.0 | `e470fbf` | 2026-12-08 11:11 CT | Trust shapes in writers / doctor / digest |
| SAC | v0.7.0 | `eafa147` | 2026-12-08 11:11 CT | Trust shapes + YAML-safe quoting |
| RKC | v0.4.0 | `0f74426` | 2026-12-08 11:12 CT | Trust + lifecycle + edge mirror |
| DEKC | v0.6.0 | `b2635e9` | 2026-12-11 08:25 CT | OKF v0.3 on second-brain-core v0.4.0 (`0c45aec`) |

Shared methodology claimed for the OKF v0.3 cut (copied across SAC/PKC/RKC/okf-plugin changelogs; DEKC has a parallel but distinct check story):

- One-pass `okf_migrate.py` with **>270** Core tests on legacy fixtures
- Retrieval checked before/after each apply; rollback if recall breaks
- **13** Tech Council rounds (Grok, Codex, Claude Opus); final **79/100**, no reproduced blockers
- Live repair of a **2,535**-file private brain: **2,293** rewritten, **242** held; second run **0** changes; "retrieval did not change"
- `OKF_RANK=derived` measured on "#315 KPIs": recall and tokens **identical** to default → ships **off**

**Assessment of that shared claim:** process discipline looks real (fail-closed migration, CI validator baselines, Tech Council). The private-brain and #315 KPI numbers are **not independently reproducible** from public checkouts. Identical copy-paste of the methodology block across plugins is a documentation risk (looks like one experiment, not four).

---

##### 1. system-architecture-capture (SAC)

###### What changed recently

| Version | Date | SHA | Highlights |
|---------|------|-----|------------|
| **v0.7.0** | 2026-12-08 | `eafa147` | OKF v0.3 trust shapes, YAML-safe quoting, OKF validator in CI |
| **v0.6.0** | 2026-12-05 | `bd40c6a` | **Code retrieval core** from retrieval lab (#344): module code bodies, BM25+identifier search, section reads, reader loop; nested `rel:` maps |
| v0.5.7 | 2026-09-19 | `8f24df0` | rg-path / fail-closed rg (baseline for retrieval claims) |

Doc: `docs/retrieval-lab.md` in the SAC repo.

###### Claimed evals & numbers

**Harness (lab):** frozen facts on book-gen + **skilz-cli @ `a6df487`** (26 tuning / 12 held out); Haiku answers; blind Sonnet judge (1 / 0.5 / 0); held-out never used for tuning; winners confirmed with 3 repeats; judge–human agreement claimed **97%**.

**Claimed before/after on plugin output (skilz-cli):**

| | Tuning | Held out | Recall@5 | Tokens |
|---|--------|----------|----------|--------|
| 0.5.7 (1 run) | **0.308** | **0.250** | **0.00** / **0.00** | ~5k |
| 0.6.0 (3 runs) | **0.840** | **0.944** | **0.73** / **0.67** | ~7k |

Not shipped: lazy reader (held-out **0.958 → 0.833**), book-gen extras, doc2query, extra hop.

###### Empirical verification (this review)

**Compared:** SAC **v0.5.7** (`8f24df0`) vs **v0.6.0** (`bd40c6a`).

**Corpus:** public `SpillwaveSolutions/skilz-cli` at `a6df487420298642d44ca15d50e301fea3387bed` (matches changelog).

**Procedure:** `sac_scan.py --domains code` + `sac_capture.py --scan-json` into separate knowledge trees; then deterministic **module-page recall@5** over 65 queries (25 non-test `src/` module-name queries + 40 symbol queries, seed `20261205`). Gold = owning `modules/<slug>.md`. **3 repeats** each version.

| Version | module recall@5 (3 runs) | mean | pstdev | stub/WriteEvent as top-1 |
|---------|--------------------------|------|--------|---------------------------|
| 0.5.7 | 0.062, 0.062, 0.062 | **0.062** | **0.000** | **0.938** |
| 0.6.0 | 1.000, 1.000, 1.000 | **1.000** | **0.000** | **0.000** |

Also: `tests/test_source_recall.py` on v0.7.0 — **OK** ×3 (test absent on 0.5.7).

**Could not re-run:** judged answer accuracy **0.25 → 0.944** (no frozen 38-question set in-repo; no Anthropic API for Haiku/Sonnet judge).

**Assessment:** Directional claim is **strongly supported**. 0.5.7 retrieval is dominated by Function/Method stubs and WriteEvents (matches lab narrative that recall@5 was ~0). 0.6.0 credits module pages and is deterministic. Our proxy is *easier* than the lab's held-out set (we get 1.00 module recall vs their 0.67 source-file recall@5), so it does **not** independently certify **0.944** judged accuracy — but the magnitude of the retrieval fix is real, not noise (pstdev 0).

**Concerns:** Baseline judged score used **1 run** vs 3 for 0.6.0; lab questions not public; Python-only code bodies.

---

##### 2. project-knowledge-capture (PKC)

###### What changed recently

| Version | Date | SHA | Highlights |
|---------|------|-----|------------|
| **v0.12.0** | 2026-12-08 | `e470fbf` | OKF v0.3 trust shapes |
| **v0.11.0** | 2026-12-06 | `a8b9323` | Opt-in BM25 + schema keyword field; follow-up reads |
| **v0.10.2** | 2026-12-05 | `734fc8c` | Nested `rel:` map edges restored (lab-found) |
| v0.10.1 | 2026-10-21 | `80712a7` | Schema completeness (pre–nested-rel / BM25) |

###### Claimed evals & numbers

Private client brain (**3,607** notes; not in repo). **36** frozen Qs (22 tune / 14 holdout). Haiku + blind Sonnet.

**v0.11.0 BM25 + keyword field (3 runs):**

| | Tuning | Held out | Tokens |
|---|--------|----------|--------|
| Before | 0.852 | 0.917 | 8.8k |
| After | **0.917** | **0.905** | **7.3k (−17%)** |

Plugin-only recall@5: tuning **0.64 → 0.73**; held out **0.86 → 0.86**.

Follow-up reads (1 run each): held out **0.893 → 0.964**; all-36 **0.917 → 0.944**.

**v0.10.2 nested `rel:`:** **597** dropped edges on that brain; judged scores **unchanged** with fix alone; graph hop rejected (1.9× tokens, recall@5 **0.69 → 0.53**).

###### Empirical verification

**Nested `rel:` edge coverage** (synthetic map with 4 expected targets; 3 runs):

| Version | SHA | Coverage of 4 edges | pstdev |
|---------|-----|---------------------|--------|
| 0.10.1 | `80712a7` | **0.25** (links: only) | 0 |
| 0.10.2 | `734fc8c` | **1.00** | 0 |
| 0.12.0 | `e470fbf` | **1.00** | 0 |

**BM25 keyword proxy** (4-note synthetic brain where answers hang on people/date/id fields; `use_rg=False`, `use_index=False`; 5 queries; 3 runs):

| Setup | recall@5 mean | pstdev |
|-------|---------------|--------|
| 0.10.2 default (terms) | **0.00** | 0 |
| 0.11.0 / 0.12.0 `--rank terms` | **0.00** | 0 |
| 0.11.0 / 0.12.0 `--rank bm25` | **1.00** | 0 |

**Source recall unit test:** absent on 0.10.1; **OK** ×3 on 0.10.2, 0.11.0, 0.12.0.

**Could not re-run:** private 3,607-note judged scores; follow-up end-to-end Haiku/Sonnet loop.

**Assessment:** Nested-rel fix is **confirmed** and was a real graph hole. BM25+keyword field shows a **large, deterministic** gain on a keyword-shaped fixture aligned with the changelog's ablation story (weight 0.25). Held-out judged gain for BM25 alone was within noise (**0.917 → 0.905**); the meaningful judged bump they emphasize is **follow-ups** (**0.893 → 0.964** held out) — that part remains **unverified** here. Private corpus → external audit limited.

---

##### 3. research-knowledge-capture (RKC)

###### What changed recently

| Version | Date | SHA | Highlights |
|---------|------|-----|------------|
| **v0.4.0** | 2026-12-08 | `0f74426` | OKF v0.3 |
| **v0.3.2** | 2026-12-06 | `0aa35a3` | Follow-up reads (`--exclude`) |
| **v0.3.1** | 2026-12-05 | `6ce59ec` | Block subject + facet tiebreak; strict verdict rule |
| **v0.3.0** | 2026-12-05 | `1a89c3a` | `rkc_sections.py` dump-section retrieval |
| v0.2.11 | 2026-11-05 | `163164b` | Pre-sections baseline |

###### Claimed evals & numbers

Real multi-vendor research corpus (six deep-research reports + ledger). Frozen/sealed questions; Haiku + blind Sonnet; key-term proxy used in loop.

**Lab / plugin claims (judged):**

| Cut | Metric | Before → After |
|-----|--------|----------------|
| 0.3.0 lab | Sealed holdout (22) | **0.705 → 0.932** |
| 0.3.0 lab | Holdout disagreements (10) | **0.55 → 0.95** |
| 0.3.1 | Former holdout disagreements (now tuning) | **0.75 → 1.00** (with verdict rule) |
| 0.3.1 | Sealed all 21 | **0.833 → 0.952** (with verdict rule) |
| 0.3.2 | Sealed all 21 | **0.952 → 0.929** (authors: gain **not proven**; shipped for parity) |

###### Empirical verification

**`tests/test_sections.py`:** v0.3.0 **10/10 OK** ×3; v0.3.1 **11/11 OK** ×3; v0.3.2 / v0.4.0 **12/12 OK** ×3. v0.2.11: **`rkc_sections.py` absent**.

**Exact block-subject regression** (same question + `per_report=1`, `cap=120` as `test_section_keeps_its_block_subject_and_facet_breaks_ties`; 3 runs):

| Version | `ab12cd3` in NOTES top section | pstdev |
|---------|--------------------------------|--------|
| 0.3.0 | **False, False, False** | 0 |
| 0.3.1 (defaults) | **True, True, True** | 0 |
| 0.3.1 `anchor_ctx=False, facet=False` | **False** ×3 | 0 |
| 0.4.0 | **True** ×3 | 0 |

**Could not re-run:** sealed 21/22 judged scores on the private six-report corpus; 0.3.2 follow-up Haiku loop.

**Assessment:** The **0.3.0→0.3.1** ranking fix that the changelog highlights is **reproduced exactly** and is deterministic. Broader judged jumps (0.705→0.932, etc.) remain **lab-reported only**. Authors correctly **did not claim** a 0.3.2 score win (sealed **0.952→0.929**); that honesty is a positive validity signal. Small sealed N (21) ⇒ one question ≈ ~0.05 score — noise floor matters (they document answer-to-answer variance on identical context).

---

##### 4. data-engineering-knowledge-capture (DEKC)

###### What changed recently

| Version | Date | SHA | Highlights |
|---------|------|-----|------------|
| **v0.6.0** | 2026-12-11 (tag; changelog header 2026-12-08) | `b2635e9` | OKF v0.3 + fail-closed migrate (#60/#62); sample validator **33 err / 246 warn → 0 / 0** |
| v0.5.3 | 2026-09-12 | `81002fd` | Plan → signal-gated orch/ELT fan-out |
| v0.5.2 | 2026-09-12 | `46c9f64` | Query-time `data-retriever` |
| v0.5.0 | 2026-08-30 | `4926577` | Retrieval ladder (SQLite/FTS5 + rg) |

###### Evals that exist

**Not** the retrieval-lab judged Q&A loop. Instead:

- Rubrics under `evaluation/` in the DEKC repo (RE aggregate threshold **0.75**; lineage **0.80**; business **0.72**; stream/job **0.70**)
- Automated partial scores: `scripts/dekc_grade.py`
- Adversarial LLM skeptics (process, not published numerical before/after in recent changelogs)
- Release notes for 0.6.0: retrieval **identity** check on sample (search/lineage/pack same ranking); Tech Council rounds; fail-closed migrate fixes

**No claimed judged-answer before/after** for DEKC in the Dec retrieval-lab wave.

###### Empirical verification

**`dekc_grade.py --bundle sample-knowledge --json`**, 3 runs each:

| Version | SHA | score | pass | pstdev | criteria (stable) |
|---------|-----|-------|------|--------|-------------------|
| 0.5.3 | `81002fd` | **0.915** | True | 0 | structural 0.9, lineage 1.0, stream/job 1.0, business 0.92, evidence 0.645, adversarial 1.0 |
| 0.6.0 | `b2635e9` | **0.915** | True | 0 | **identical** |

**`tests/test_retrieval_ladder.py`:** OK ×3 on both 0.5.3 and 0.6.0.

**Assessment:** Recent DEKC release is a **schema/migration correctness** cut, not a retrieval quality leap. Automated grade **unchanged** — consistent with "retrieval did not change" messaging. Rubric/adversarial RE grading is a **different** eval family (capture fidelity), sound as a gate, but **no public before/after RE scores** were claimed or found for this window. Evidence criterion stuck at **0.645** on the sample (below some human-rubric bars) — grade still passes via other weights.

---

##### 5. okf-plugin (shared substrate)

| Version | Date | SHA | Role in this story |
|---------|------|-----|--------------------|
| **v0.9.0** | 2026-12-08 | `8aeb498` | OKF v0.3 envelope; derived rank opt-in (off) |
| v0.8.5 | 2026-12-05 | `7ad38f0` | Nested map keys no longer clobber `type` |
| v0.8.4 | 2026-12-05 | `14aeee0` | Nested `rel:` parse (same lab finding as PKC 0.10.2; recall@5 hop experiment **0.69 → 0.53**) |

Shared harness: **second-brain retrieval lab** (planning-board #344 / #315), not a package inside these four repos. Frozen questions and private brains are **outside** public plugin trees. okf-plugin contributes parser/validate/pack ranking; domain retrieval gains land in SAC/PKC/RKC.

---

##### Empirical method notes (controls)

| Control | What we did |
|---------|-------------|
| Same machine | Cloud VM, 2026-12-11 |
| Version pinning | `git worktree` detached at release tags (SHAs above) |
| Same corpus | skilz-cli @ `a6df487` for SAC; shared fiction fixtures for RKC/PKC synthetics; each DEKC tag's own `sample-knowledge` |
| Repeats | 3 runs wherever scores reported; pstdev recorded |
| Stochastic LLM judge | **Not available** (`ANTHROPIC` unset) — stated as blocker, not estimated |
| Lab frozen Q sets | **Not in public repos** (org code search for sealed/holdout artefacts returned 0) |

---

##### Overall verdict

**The December effort went well on engineering honesty and on the retrieval cuts that shipped with measurable harnesses — with uneven coverage across the four plugins.**

1. **SAC 0.6.0** is the clearest win: lab claims are ambitious (**0.25 → 0.944** held-out judged), and our independent skilz-cli capture/search proxy shows a **deterministic collapse of stub pollution** (module recall@5 **0.062 → 1.000**, pstdev 0). Judged accuracy itself is still **lab-only**.
2. **RKC 0.3.x** methodology is the most carefully documented (sealed sets, disclosed retuning, 0.3.2 **non-claim**). We **reproduced** the headline 0.3.1 block-subject fix exactly; large judged deltas remain unreplicated without the private corpus + API.
3. **PKC 0.10.2 / 0.11.0** fixes are real (nested edges **0.25 → 1.0** coverage; BM25 keyword proxy **0 → 1** on a schema-keyword fixture). The private-brain judged follow-up bump is plausible but **unverified** here; BM25 alone was already near ceiling on holdout in their own table.
4. **DEKC 0.6.0** succeeded as an **OKF v0.3 / migrate fail-closed** release (validator 33/246 → 0/0). It is **not** part of the retrieval-lab accuracy race; our grade scores are **flat at 0.915**.
5. **Shared validity risks:** private corpora and unpublished question files; LLM-as-judge without public transcripts; tiny sealed N for RKC; copy-pasted OKF v0.3 methodology block; SAC baseline judged run count = 1. None of that invents the gains we *could* measure — those gains are large and zero-variance on deterministic proxies.

**Bottom line:** Recent capture-plugin releases couple a coordinated OKF v0.3 migration with a serious retrieval-lab pass on SAC/PKC/RKC. Independent side-by-side runs **confirm** the mechanical retrieval improvements (SAC module recall, RKC block-subject ranking, PKC nested edges + BM25 keywords) and show **no DEKC grade regression**. The headline LLM-judged percentages are **credibly reported** but **not re-executable** from public artifacts without the private brains and model API.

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
