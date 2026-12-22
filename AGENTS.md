# AGENTS.md — System Architecture Capture

SAC builds a **second brain** for repos/monorepos by reverse-engineering modern application systems into OKF knowledge (extends PKC).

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

## Hosts

| Host | Manifest |
|------|----------|
| Claude Code | `.claude-plugin/` |
| Grok Build | `.grok-plugin/` (+ Claude zero-config) |
| Codex | `.codex-plugin/plugin.json` + `hooks/hooks.json` + `skills/` |
| OpenCode | `.opencode-plugin/plugin.json` + `skills/` |
| Agent Plugins 1.0 | Root `plugin.json` |
| Grok Bot | Skills + `docs/GROK_BOT.md` (not a Claude-style install) |
| LangChain Deep Agents | `skills=` / SkillsMiddleware — `docs/LANG_CHAIN_DEEP_AGENTS.md` |

Write isolation: `docs/ISOLATION.md`. Open `/sac-session` before writing a shared second brain.

## Entry points

- Agent: `architecture-orchestrator` (capture) · `architecture-retriever` (query-time)
- Skill: `sac-reverse-engineer` · `sac-retrieve`
- CLI: `python3 scripts/sac_orchestrate.py --scan-root <repo> --system "Name"` (plans first)
- Plan only: `python3 scripts/sac_orchestrate.py --plan-only --scan-root <repo> --system "Name"`

## Sub-agents

Reverse-engineer: **plan** (`sac_plan.py`) then fan-out — domain walkers (codebase-walker · iac-reverse-engineer · network-iam-topology · cicd-reverse-engineer · identity-auth-discoverer) plus **signal-gated specialists** (Java (Gradle / Maven) / typescript / python / rust / other language walkers; terraform / cdk / helm / kustomize / cfn / pulumi). wiki-ticket-ingester · graph-builder (join after children). Do not spawn a specialist the plan did not list.

Query-time: **architecture-retriever** — spawn-for-retrieve. Parent does not run `sac_search` / `sac_pack` / `sac_blast_radius`. Consume the retrieval card only.

## Invariants

OKF Markdown only · no invented edges · scrub secrets · cloud/stack agnostic patterns · progressive disclosure packs (2-hop default)

## Tests

```bash
python3 tests/test_sac.py
python3 tests/test_isolation.py
bash tools/ci-local.sh
```

## Provider connectivity

External systems (wiki, tickets, cloud APIs, IdP admin) are reached via host **skills/MCPs**. SAC normalizes exports and scans git trees — it does not re-implement every provider.

When designing new features/services/APIs/apps against a captured estate, use skill `sac-design-with` (spawn `architecture-retriever` / `sac-retrieve` first; consume the card only).
