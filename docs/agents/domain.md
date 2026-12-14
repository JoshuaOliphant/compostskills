# Domain docs

How agents read this repo's domain documentation before working in it.

## Before exploring, read these

- `CONTEXT.md` at the repo root.
- `docs/adr/`: the ADRs that touch the area about to change.

If a file doesn't exist, proceed without it. Don't flag the absence or create the file up front;
`compost:spec` and `compost:deepen` create them when a term or decision actually settles.

## Layout: single context

```
/
├── CONTEXT.md
└── docs/adr/
```

## Use the glossary's vocabulary

Name domain concepts (in issue titles, test names, hypotheses, refactor proposals) with the terms
`CONTEXT.md` defines, never the synonyms it lists under _Avoid_. A concept missing from the
glossary is either invented language to reconsider or a real gap for `compost:spec` to fill.

## Keep the semantic invariants

`CONTEXT.md` may list Semantic invariants: laws central to what the context means, each with the
side to err on. Resolve a failure mode they cover on that side without asking. When a task would
break one, keep the law: build the law's side, record the conflict (what, why, cost if wrong) as
an issue comment, and proceed. Changing a law is a spec decision, never an implementation detail.

## Flag ADR conflicts

When work would contradict an ADR, say so explicitly instead of overriding it quietly:

> Contradicts ADR-0007 (event-sourced orders), but worth reopening because...
