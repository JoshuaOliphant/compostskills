# Product

<!-- impeccable:product-schema 1 -->

Facts marked (inferred) come from the repo, the spec (OLI-434) and the product write-up, not from an interview with the owner. Confirm or correct them.

## Platform

web

## Stack

delegated: static HTML and CSS in `website/`, no build step, served by Cloudflare Pages (the same host as the owner's other sites). Chosen so the page needs nothing installed and every `claude/*` branch gets a preview address.

## Users

- Power users of AI coding agents (Claude Code first) who already collect skills from several GitHub repos, copy them, and edit them by hand. They are the first audience, reached through the open-source CLI. (from the spec)
- Later and paying: teams who share a remix and review upstream updates together, and non-developers who want the same thing without git. Not served by this page yet. (from the write-up)

## Product Purpose

compostskills lets a person bring in agent skills from anywhere, make their own versions (remixes), install those versions into the tools they use, and see exactly what changed upstream where it touches their versions. Success: a person keeps their own edits and still gets upstream's improvements, deciding section by section.

## Positioning

- It tracks a skill section by section (frontmatter, each heading, each file), so an upstream change shows up only where it touches a section your remix took, as an update card.
- Every update card gets a ruling: adopt, adapt or ignore, logged with a note. Nothing moves on until every card is ruled.
- It never runs a file it fetched, and it flags any upstream change that adds or changes code.
- No git words in anything a person reads, though git is underneath.
- It grew out of compost, the owner's own skills repo, whose pile.toml it reads unchanged. (inferred: the owner says he has never seen anyone remix skills the way he does)

## Operating Context

Terminal on the person's own computer; skills live in `~/.claude/skills`, a project's `.claude/skills`, and installed plugins. Everything compostskills keeps lives in `~/.compostskills`, which can sit in a synced folder.

## Capabilities and Constraints

- Commands: scan, add (GitHub repo or local folder, or link a hand-copied skill to its upstream), remix, lineage, status, rule, advance, install (Claude Code personal or project, or any folder).
- Requires git 2.40 or newer for GitHub sources. Python, run with uvx.
- The repo is public under the MIT license, and releases are on PyPI.
- Scheduled watching, a hosted service and the paid tiers do not exist yet. Do not claim them.
- `scan`, `fit` and `install --tool claude-code` need Claude Code. Everything else works with any agent that reads skills from a folder.

## Brand Commitments

- Name: compostskills, lower case, one word. Domain compostskills.com (owned).
- Vocabulary from CONTEXT.md: source, snapshot, remix, section, lineage, update card, ruling, install. Avoid commit, branch, merge, rebase, SHA, HEAD, clone, pin.

## Evidence on Hand

- Real CLI behaviour and wording in README.md and the test suite. Any terminal output shown on the page must match what the CLI prints, or be labelled as an example.
- No users, testimonials, metrics, pricing or press. Do not invent any.

## Product Principles

- The person decides; the tool shows. compostskills never adopts a change on its own.
- Err on showing too much: no upstream change that touches a remix is silently dropped.
- Fetched files are untrusted: copied, flagged, never run.
- Plain words over git words.
