# Changelog

## 0.9.0 - 2027-01-02

`compostskills view` takes the place of `garden`. It saves one plain page of your skills, with the
ones you changed first.

- **Your version beside the original.** A part you edited shows both, with the words that differ
  marked. On a phone it starts with yours, and a button shows the original or both.
- **What only the original has.** A part that nothing in your version matches keeps its place among
  the others, and you can read it. What it says may still be in your version in other words, so
  the page no longer calls it left out.
- **Find and step through.** Show only what you edited or wrote, search every part and its original,
  and go from one change to the next with a button or a key.

The drawings are gone, and so are the pictures of one skill. The page is `skills.html` in
compostskills' folder. You can delete the `garden` folder beside it. `compostskills garden` still
works: it saves the new page and says the new name. `garden --mine` is now `view --mine`, and your
marks stay.

## 0.8.1 - 2027-01-02

`compostskills` with no command shows the help page. It used to print an error. The page now ends
with the command to start with. A script that ran it with no command and expected exit code 1 now
gets 0.

A command piped to a program that stops reading early, as in `compostskills status | head -3`, now
stops without a message. It used to print a Python error under output that was right. A script that
sets `pipefail` sees exit code 141 when some of the output went unread. `fit` then keeps the report
of the runs you paid for. When nobody reads its progress any more, it finishes the run it is on and
starts no others.

The repo also holds a plugin that teaches Claude to use compostskills with you. It is in the repo's
`plugin` folder. It has one skill, `/compostskills:remix`, and no scripts. Claude shows you each
update card, suggests a ruling and waits for your yes. You install the `compostskills` command
yourself, as before.

## 0.8.0 - 2026-12-29

`compostskills update` updates compostskills itself to its newest version, with the uv or pipx you
installed it with. It also moves a copy you installed at a fixed version. Your skills and remixes
stay as they are.

Versions before this one don't have the command, so get this one with `uv tool install
compostskills@latest` or `pipx upgrade compostskills`.

## 0.7.2 - 2026-12-29

This release closes two security holes. Update before you next add a skill on a Mac, or run `fit` on
Linux.

- **A skill could come in changed on a Mac.** Most Mac disks take `SKILL.md` and `skill.md` for one
  file, so a skill holding both came in with one put in place of the other, and nothing said so.
  `add` and `status` now refuse a skill this computer's disk can't keep as it is upstream. On a Mac,
  run `status` before your next `rule`. It names a skill that came in changed for as long as upstream
  holds both names.
- **A check could send a message out of `fit`'s sandbox on Linux.** In 0.7.0 and 0.7.1 it could use a
  raw pair of Unix sockets to reach a program outside that listens on a Unix datagram socket. Files
  and the network were still closed to it. The sandbox now refuses such a pair.

Reading an edit on the garden page takes less scrolling and less guessing.

- **Change below** takes you to a change that is farther down in a long part, and says so when the
  next one is above, or along a wide table. In the list, a button does the same, and takes you to a
  match of your search too.
- Going from part to part shows where you are, such as "3 of 13", between two arrows.
- The way out of a part is a button that says **Close**.
- **As it came** says so when you took no words out.
- In the list, the count beside each kind of part follows your search.
- Find a plant and the Garden and List switch stand on a plain band once you scroll, so the garden no
  longer shows through between them.

## 0.7.1 - 2026-12-29

On a Mac, `fit` now lets the agent edit files in its copy of your project. In 0.7.0 and earlier, Claude
Code could refuse those edits, because a Mac's temp folder goes by two names and `fit` allowed only
one of them. A run whose fix was right could then count as a fail, so run again any fit test you did
on a Mac.

## 0.7.0 - 2026-12-29

`fit` now runs each task's check in a sandbox. The check has no network, writes only in its copy of
your project and a temp folder, and can't read the places sign-in secrets are usually kept. Before,
a check ran with your own access, on files the agent may have changed. Update before your next fit
test, above all of a skill you didn't write.

Some tasks files need a change:

- Put anything a check downloads in `setup`, which runs before the agent and has the network.
- With uv, use `setup = "uv sync"` and start checks with `uv run --no-sync`.
- A check can't reach a database or server running outside the sandbox, use a Unix socket, or write
  to a fixed path under `/tmp`. On a Mac it can't start a local server either.

On Linux, `fit` needs bubblewrap (`apt-get install bubblewrap`), as Claude Code's own sandbox does.
Where the sandbox is missing or doesn't hold, `fit` says so and stops before it runs anything.

The garden page shows your edits both ways. In a part you edited, **As it came** now has the words
you took out struck through, and a line tells you when words are gone. Only a real change is marked,
down to the word. Bold, italics, code and tables look like what they are, with every character still
there.

- **Go through one kind of part.** Press Flower, Leaf, Fruit or Cut stem in the key, pick one, and
  the up and down arrows take you to the next of that kind anywhere in the garden.
- **Search the list.** Type in **Search every part** to see only the parts that hold those words.
- **More of the garden on the first screen.** The plants start higher, several beds share a row where
  they fit, and Find a plant and the Garden and List switch stay in reach as you scroll.
- The mark under the mouse is outlined before you press it, the panel at the bottom keeps one height,
  and Escape closes one thing at a time.
- The page says when it was saved, and at the end what to run next: to bring in another skill, see
  what changed upstream, or draw the garden again. When a skill can't be read, it says what to run to
  see why.
- The pepper's white flower has a darker outline.

The words are plainer everywhere the garden counts parts: "you edited" and "you wrote", in the page,
in one plant's picture and at the terminal.

## 0.6.0 - 2026-12-27

`garden` grows all your remixes as vegetables on one page, and saves it to open in your browser. The
skills from each source share a bed: tomatoes, peas, peppers or eggplants. A leaf is a part that
came with the skill, a flower on its leaf is one you edited, and a fruit is one you wrote. A cut
stem is a part of the original that yours leaves out, and it goes on the compost heap. Pick any
of them and the page shows what it says, with your words marked in a part you edited. A new skill
never moves the others.

**List**, at the top of that page, shows the same skills as a plain list instead, with every part to
open and read, or only the ones you edited, wrote or left out. The page holds your skills' text, so
whoever you send it to can read them.

`garden <remix>` draws one plant and saves it as a picture.

`garden --mine <remix>` marks a skill you wrote yourself, and every part of its plant is a fruit.
`--not-mine` takes the mark off. No other command's output is different, apart from the message below.

On a git older than 2.41, `add` and `status` now say which git you have and which one reading skills
from GitHub needs. Before, they said only that the skills could not be read.

## 0.5.1 - 2026-12-24

When upstream undoes a change and later makes it again, `status` now shows it as a new update card,
and `advance` waits for your ruling. Before, the ruling you made the first time was reused without
asking: the source moved on, your remix kept the old text, and `status` said it was up to date. A
ruling still holds until you `advance` the source, however often you run `status`.

If you already moved past such a change, this version doesn't bring it back. `lineage <remix>` lists
the section as edited though you never edited it, and the section's next update card lets you adopt
upstream's text.

Rulings you made with an earlier version still hold. You may be asked once more about one if the
skill had already gone back to the version you ruled on.

## 0.5.0 - 2026-12-24

`rule <remix> <section> adopt` no longer replaces your own edits without saying so. When it would
replace or take out text you wrote, it stops, shows the lines that would go, and changes nothing.
Add `--replace` to take upstream's version anyway: compostskills first keeps a snapshot of your
remix as it was, and tells you where. Sections you haven't edited are adopted as before.

If a script or an agent of yours adopts over edits, it now gets exit code 1 until it passes
`--replace`.

Adopting a changed file takes only what upstream changed: a file you made able to run stays that
way, and your text stays when upstream changed only whether the file can run.

## 0.4.4 - 2026-12-21

`status` counts the changed files that feed nothing of yours in one line instead of listing them;
`status --all` lists them. `status --json` and `lineage --json` print one JSON document for a
program or an agent to read. At a terminal, `status` and `lineage` print card headers, diffs and
section statuses in color; `NO_COLOR` turns it off and `FORCE_COLOR` turns it on. When a plugin
was installed more than once, `scan` labels its skills with the full plugin id and says so on
stderr.

## 0.4.3 - 2026-12-21

A heading of your own added after a section no longer makes that section read edited: blank
lines at the end of a section don't count as a change in `lineage`, so its update card says you
haven't edited it. Adopting upstream's version of such a section keeps your blank lines, so your
heading stays apart from it.

## 0.4.2 - 2026-12-20

`install <remix> --to <folder>` writes a remix into any tool's skills folder, as
`<folder>/<remix>`, with its NOTICE and marker, for agents other than Claude Code. It follows the
same rules as `--tool claude-code` on what it may write over, and refuses a missing folder or any
install that would land in or on compostskills' own folder. The README now opens with what
compostskills does, a quick start for keeping your own copy of a skill repo, and which commands
need Claude Code.

## 0.4.1 - 2026-12-20

`fit --sections` now splits the usual skill shape, one `# Title` over its `##` sections, into an
arm per `##` section and one for the title's own text, instead of a single arm that took out the
whole body. A heading with no text of its own under it no longer gets an arm.

## 0.4.0 - 2026-12-20

`fit` runs a fit test: your own Claude Code works your own tasks with no skill, with the upstream
skill and with your remix, and the task's check command decides each run. The tasks live in
`.compostskills/tasks.toml` in your project, and a preview names the arms, the tasks, the runs,
the cost ceiling ($5 unless `--ceiling` says) and any code in the skill before anything runs.
Each run gets a fresh copy of the project, a fresh home and settings folder, and a sandboxed
shell with no network. The report gives each arm's verdict against no skill, and the remix's
against upstream: helps, hurts, too close to call or not enough runs. Runs stop once no remaining
run could change a verdict, and spending stops at the ceiling. `--sections` takes each top-level
section of SKILL.md out in turn to show which ones earn their place, and the report lists which
of the skill's files the agent opened. Every fit test keeps its report in `fits/`, and `lineage`
ends with the last fit test's verdicts.

## 0.3.1 - 2026-12-19

When the computer stops a command, such as a folder you can't write or a full disk, the command
now says what it couldn't use and why in one line and exits 1, instead of printing a Python
traceback; as before, it leaves nothing half done. `lineage` reads a heading as renamed only when
a heading of your own in its place keeps at least half of its text, so a section you deleted and
replaced with your own now reads "removed from your remix". A license file that only names the
MIT License by its title reads "MIT (by name only)", and a remix's NOTICE still carries the MIT
text for it.

## 0.3.0 - 2026-12-19

A copy that is behind its upstream can be linked where it started. `add --path <folder> --from
owner/repo/path --at <version or day>` links at an earlier upstream version, given as `status`
shows it or as a day (the newest version on or before it), so the next `status` shows every
update card since and `lineage` tells your edits from upstream's. A second skill linked from
the same repo now joins the source already recorded for it, at that source's version, instead
of being refused; `status` then reports the repo once. Joining a source that `status` has
already compared makes `advance` wait for a new `status`.

## 0.2.0 - 2026-12-15

compost can drop `pile.py`'s drift tracking for compostskills. `status --paths --references`
adds compost's reference sources; `diff <source> <path>` shows one upstream file's change;
`advance <source> --to <version>` moves one of compost's own sources on, taking a version as
`status --paths` shows it; `notice [--check]` writes or checks compost's `NOTICE` byte for byte
as `pile.py` does. Every compost source in a manifest is now checked whatever its role. An
input or frozen source with no copyright line is refused, as `pile.py` refuses it, and so is a
`repo` that isn't `owner/repo`, a `pin` that isn't a full version or an empty license, whose form
`pile.py` doesn't check.

## 0.1.0 - 2026-12-15

First release on PyPI. The `compostskills` CLI scans the skills Claude Code can see, brings in
skills from GitHub repos or local folders, keeps remixes with their lineage, shows upstream
changes as update cards you rule on, and installs remixes into Claude Code. MIT licensed.