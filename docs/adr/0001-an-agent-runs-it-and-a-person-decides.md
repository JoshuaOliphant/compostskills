# An agent runs compostskills, and a person decides

compostskills is built for an AI agent working on a person's behalf. The agent runs the commands,
reads the update cards, explains them, and can write a version that joins the person's words with
upstream's. The person decides each ruling, each install, and anything that replaces words of
theirs. The first spec (OLI-434, the core library and command line) put a person at the terminal
first and let their agent stand in. Comparing upstream's text with your own edits is work a person
can hand over. What goes into a skill isn't, because their agent will follow it.

## Considered options

- **A person at the terminal first, with an agent allowed.** We started here. It assumes a reader
  who notices when a line is wrong, and an agent passes that line on as fact.
- **The agent decides too.** An update card holds a stranger's text, and that text can be written to
  steer whoever reads it. The one who reads it shouldn't also be the one who lets it in.

## Consequences

- What a command says has to be right on its own. A label such as "edited" can't depend on a person
  remembering what they did.
- Every command still works by hand and speaks plain words, because the person reads what the agent
  shows them.
- The tool doesn't enforce the second half. An agent can rule and install without asking, as
  `SECURITY.md` says, and a ruling doesn't record who made it. Until that changes, asking first is
  up to the agent and the instructions it was given.
