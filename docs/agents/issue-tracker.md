# Issue tracker: Linear

Specs, slices, and maps for compostskills live as Linear issues in workspace `oliphant`, team
**OLI** (Oliphant), project **compostskills**. Use the Linear connector's tools (`mcp__Linear__*`);
there is no CLI. Pass `team: "OLI"` and `project: "compostskills"` on every create, and add the
label `repo:compostskills` so issues can be told apart from compost's in the shared OLI team.

Pull requests stay on GitHub at `JoshuaOliphant/compostskills`, opened as drafts. Merge rule (the
person's word, 2026-12-14): agents merge their own pull requests once they are reviewed and tested,
and pause to ask only for something particularly important. A spec still goes to him for review
before it is sliced.

## Commands

- **Create:** `save_issue` with `team`, `project`, `title`, `description` (Markdown, real newlines),
  `labels`. It returns the identifier.
- **Read:** `get_issue` (`id: "OLI-17"`), then `list_comments` (`issueId`); `get_issue` does not
  return comments.
- **List:** `list_issues` with `team`, `project`, and `label`, `state`, `parentId`, `query` as
  needed. Follow `cursor` while `hasNextPage` is true.
- **Comment:** `save_comment` with `issueId` and `body`.
- **Labels:** `save_issue` with `id` and `addLabels` / `removeLabels`. Never pass `labels` on an
  update: it replaces the whole set.
- **Close:** comment first, then `save_issue` with `id` and `state: "Done"` (`"Canceled"` for a
  won't-do). Opening a pull request is not done: move the issue to `In Review` then, and to `Done`
  when the pull request merges.
- **Sub-issue:** `save_issue` with `parentId: "OLI-<parent>"`.
- **Blocking:** `save_issue` with `blockedBy: ["OLI-<n>"]`, plus a `Blocked by OLI-<n>` line in the body.
- **Branch name:** the issue's `gitBranchName` from `get_issue`.

Write `OLI-<n>` for Linear issues and a full URL for GitHub ones; a bare `#42` links wherever Linear
guesses.

## Labels

| Role | Label | Meaning |
|---|---|---|
| Spec | `spec` | The parent issue holding a spec from `compost:spec` |
| Ready for agent | `ready-for-agent` | A slice an agent can build without a person |
| Ready for human | `ready-for-human` | A slice that needs a person (credentials, a manual step) |
| Map | `map` | A map issue for long, foggy work |
| Decision | `decision` | A decision sub-issue of a map |
| Repo | `repo:compostskills` | Every issue for this repo |

## Records

- **Rulings** (a decision made without stopping: what, why, cost if wrong) are comments on the
  issue being worked, summarized in the pull request.
- **Progress** is the sub-issues of the parent plus the git log. Commits and pull request bodies
  name the issue (`OLI-<n>`).

## Pull requests (GitHub)

Use `gh api` (REST); `gh pr` is not available in every session.

- **Open (draft):** `gh api repos/JoshuaOliphant/compostskills/pulls -f title=... -f head=<branch> -f base=main -f body=... -F draft=true`
- **Read:** `gh api repos/JoshuaOliphant/compostskills/pulls/<n>`
- **Comments:** `gh api repos/JoshuaOliphant/compostskills/pulls/<n>/comments` and `issues/<n>/comments`
- **Ready for review:** `gh api -X POST repos/JoshuaOliphant/compostskills/pulls/<n>/ccr/ready_for_review`

### Checks

After every push: `gh api repos/JoshuaOliphant/compostskills/commits/<sha>/check-runs --jq '.check_runs[] | [.name,.status,.conclusion] | @tsv'`.
