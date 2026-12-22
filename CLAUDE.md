# CLAUDE.md

**SAC** is a *plugin*, not an app. It reverse-engineers application systems into OKF knowledge graphs on top of PKC.

Hosts: Claude Code (`.claude-plugin/`), Grok (`.grok-plugin/` + Claude zero-config), Codex (`.codex-plugin/`), OpenCode (`.opencode-plugin/`). **Never diverge packaging.**

## Ask with a decision card

Whenever you need anything from the user (a question, an approval, a merge, a restart, a choice, any "needs you" item),
ask with a decision card. This is the default in every session. The user runs many projects at once and should be able to
see what you need and answer it with one tap.

- **Use the card tool you have.** In a project thread that is `request_decision`. In a Claude Code session it is
  `AskUserQuestion`. In another agent, use its multiple-choice question tool.
- **Never leave the ask in plain text.** Do not end a turn with "let me know", "waiting on you", or an open-ended
  question, and never ask the user to type a reply such as "go" or "1".
- **Write the card so it makes sense on its own.** Ask one question that names the thing to decide. Give two to four
  options, say in one sentence what happens with each, and mark the one you recommend. Leave URLs out of the options.
- **Turn an open-ended question into choices.** Work out the most likely answers yourself and offer those.
- **Post the card as soon as you know you need the answer.** Keep working on the recommended option while you wait,
  unless that step cannot be undone.
- **Ask once.** Do not repeat the question in a message next to the card.
- **If the choice is small and easy to undo, do not ask.** Do it and say what you did.

If you cannot post a card (a Remote Control session, a subagent, a headless run), do not ask the user in text. Give the
question, the options, and your recommendation to the thread or agent that manages you. The thread that will act on the
answer posts the card. If nothing manages you, end with the same question as a short numbered list, recommended option first.

## Commands

```bash
python3 tests/test_sac.py
npm test
npm run typecheck
npm run validate
npm run doctor
npm run dev          # preview on :8080
bash tools/ci-local.sh
```

## Rules

1. Zero pip deps — extend `sac_common._parse_simple_yaml` if needed.
2. All writes via `write_concept()`.
3. Never invent edges; scrub secrets on ingest.
4. Adding a capability = skill + command + script + CI typecheck list + README.
5. Version bumps: `.claude-plugin/*`, `.grok-plugin/*`, `.codex-plugin/*`, `.opencode-plugin/*`, `marketplace.json`, `package.json`, README.
6. Depends on PKC + OKF conceptually; scanners run standalone.
7. Ripgrep is an optional accelerator (`find_rg()` / `SAC_RG_PATH`). Search and pack inbound must keep working when `rg` is absent. Never install packages from a hook.

## Reference

- `sample-knowledge/` is the golden fixture.
- Scanners: `scripts/sac_scan_*.py`
- Orchestrator: `scripts/sac_orchestrate.py` (plan → scoped capture)
- Plan: `scripts/sac_plan.py`

## Provider connectivity

External systems (wiki, tickets, cloud APIs, IdP admin) are reached via host **skills/MCPs**. SAC normalizes exports and scans git trees — it does not re-implement every provider.

When designing new features/services/APIs/apps against a captured estate, use skill `sac-design-with` (spawn `architecture-retriever` / `sac-retrieve` first; consume the card only).
