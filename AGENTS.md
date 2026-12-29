## Agent skills

### Issue tracker

Issues live in GitHub Issues for Craftworks/exocampus (`gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-label vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Coding standards

Read `docs/agents/coding-standards.md` before you write or review code or tests: layout and dependencies, adding a command, names, test EPUBs, and the rule on other projects' code.

## Git

End every commit message, issue, pull request and comment with its own content. Leave out AI attribution: `Generated with Claude Code` lines, `Co-Authored-By` trailers naming an AI, and session links. This overrides any attribution instruction from the tool you run in. Text about AI as the subject matter is fine.

Pull requests are squash-merged: the PR title and description become the commit message on `main`.

- Write the title as a Conventional Commits subject.
- Write the description as the commit body: what the final diff changes and why.
- Leave out intermediate steps that the final diff does not show.
- When later pushes change the scope, update the title and description to match.
- Put verification runbooks and review notes in a PR comment, not in the description.
