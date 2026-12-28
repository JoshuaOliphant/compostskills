# compostskills

People bring in agent skills from many places, make their own versions, see what changed upstream where it touches those versions, and install them into the tools they use.

## Glossary

- **Source**: a place skills come from: a repo with an upstream to watch, or a local folder with none.
- **Origin**: where an installed skill came from: a source and the skill's folder in it (`owner/repo/<folder>`), or unknown for a loose skill nobody has linked yet.
- **Snapshot**: an exact, immutable copy of one skill at one version, known by a content id (`sha256:...`). The same files always give the same id.
- **Remix**: the person's own editable version of a skill, started from a snapshot.
- **Section**: a part of a skill: the frontmatter, the text before the first heading, each heading with its text up to the next heading of any level, or any other file. Known by its heading path.
- **Lineage**: which snapshot section each remix section came from, and whether it is unchanged, edited, the person's own, removed, or no longer in the remix (its heading was renamed, and the new heading keeps at least half of its text).
- **Update card**: one upstream change that touches a section a remix came from.
- **Ruling**: what the person or their agent decided about an update card: adopt, adapt or ignore. It holds until the source moves on.
- **Pending version**: the upstream version the last status compared against; rulings and advance refer to it.
- **Garden**: every remix as a plant, on one page.
- **Plant**: a picture of a remix as a vegetable. SKILL.md is its tallest stem, with its sections in order from the ground up. Each top-level folder of other files is a smaller stem, and files in no folder share one.
- **Bed**: the plants of the remixes made from one source, all the same vegetable, under a sign with the source's name and license.
- **Leaf**: a part of a remix that holds the words it came with.
- **Flower**: on its leaf, a part that came with the skill and that the person edited.
- **Fruit**: a part the person wrote. In a skill the person marked as theirs, every part is one.
- **Cut stem**: a part of the original that the remix leaves out, or several that stood side by side. Say "left out", not "deleted": the person may never have had it.
- **Compost heap**: the list of every part left out of the garden's remixes. Picking one shows what it said.
- **List**: the garden's skills as plain rows, one to a part, with no plants, and a search over what each part says. Not another command: the same page.
- **As it came**: what a part the person edited said before, with the words they took out struck through. Beside it is **Your version**, with the words they put in marked. A part written nearly anew has no marks, and says so.
- **Install**: writing a remix into a tool's skills folder, with a NOTICE and a marker file.
- **Tool adapter**: finds installed skills and installs remixes for one agent tool (Claude Code first).
- **Upstream adapter**: fetches a source at a version and reports its current version (GitHub first).
- **Fit test**: a remix or skill tried on the person's own tasks in one project, in arms, each run in a clean copy of the project's saved files.
- **Task**: a prompt for the agent and a check command whose exit code says whether the work is done, kept in the project's tasks file.
- **Arm**: what the agent gets as the skill in a run: no skill, the upstream snapshot, the person's remix, or a section arm.
- **Top-level section**: the intro, or a heading at the shallowest level a SKILL.md uses with every deeper heading under it (a deeper heading before any top-level one stands alone). A level holding only one heading, such as a lone `# Title`, is stepped past to the level below it, and the title keeps only its own text before the first heading under it; a heading with no text of its own is no section.
- **Section arm**: an arm that runs the skill under test with one top-level section of its SKILL.md taken out, weighed against the whole skill.
- **Fit report**: a fit test's passes, cost and time per arm and task, and each arm's verdict.
- **Verdict**: helps, hurts or too close to call, for an arm against the one it is compared with; "not enough runs" when the runs that counted (not stopped early, not ended on an error) can't settle it.

Avoid in anything a user reads: commit, branch, merge, rebase, SHA, HEAD, clone, pin. Say "version".

## Semantic invariants

- A snapshot never changes once stored. Err on refusing a damaged one.
- No upstream change that touches a section a remix came from is ever silently dropped. Err on showing too much.
- compostskills never runs a file it fetched. The one exception, settled in OLI-533 (Q3): a fit test the person confirmed after its preview may hand a fetched skill to their own agent, in a throwaway copy, with its shell sandboxed and no network. The task's check, which runs files that agent may have changed, runs in a sandbox too.
