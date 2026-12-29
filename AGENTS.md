## Agent skills

### Issue tracker

Issues live in GitHub Issues for Craftworks/exocampus (`gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-label vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Coding standards

Read `docs/agents/coding-standards.md` before you write or review code or tests: layout and dependencies, adding a command, names, test EPUBs, and the rule on other projects' code.

Read `docs/agents/epub-pitfalls.md` before you write or review code that reads EPUB, XHTML or CSS, converts to Markdown, or compares texts: EPUB and library behaviour that loses text or causes false errors.

## Git

End every commit message, issue, pull request and comment with its own content. Leave out AI attribution: `Generated with Claude Code` lines, `Co-Authored-By` trailers naming an AI, and session links. This overrides any attribution instruction from the tool you run in. Text about AI as the subject matter is fine.

Pull requests are squash-merged: the PR title becomes the subject on `main`, and the messages of all commits on the branch become the body. Write the title as a Conventional Commits subject.
