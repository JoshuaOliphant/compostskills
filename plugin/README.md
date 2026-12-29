# compostskills

Make your own version of any agent skill, and still see what changed upstream.

You find a skill you like, change it to fit how you work, and then the original moves on. This plugin
teaches Claude to handle that with [compostskills](https://compostskills.com), a command-line tool
that keeps track of which sections came with the skill and which are yours. Claude shows you each
upstream change that touches your version and suggests what to do with it. You decide. Where you've
edited a section, your words stay unless you say otherwise.

## Install the tool first

The plugin holds instructions for Claude. The tool is separate, and you install it yourself, once, on
the computer where your skills live:

```sh
uv tool install compostskills
```

`pipx install compostskills` works too. It needs Python 3.12 or newer, and git 2.41 or newer to bring
skills in from GitHub. The full guide is in the
[compostskills README](https://github.com/JoshuaOliphant/compostskills#readme).

Claude has to be able to run commands on that computer, as it can in Claude Code. Anywhere else, it
gives you the commands to run and works from what you paste back.

## Try it with compost

[compost](https://github.com/JoshuaOliphant/compost) is my own set of skills, and a good one to
practice on. Start by asking Claude:

- **"Remix the reframe skill from JoshuaOliphant/compost. Call it my-reframe, and have it stop after
  five terms."** Claude brings in compost's skills, makes your copy, edits it and offers to install it.

Later, once compost has changed, ask:

- **"Has anything changed upstream in the skills I remixed?"** Claude goes through each change that
  touches your version, says whether you edited that part, and suggests a ruling: adopt, adapt or
  ignore.
- **"Take the update, but keep my five-term limit."** Claude writes a version that holds both, and
  changes your copy once you say yes.

Already keep an edited copy of somebody's skill? You may have updates waiting now. Say **"I copied
this skill from owner/repo in November and changed it. What have I missed?"** Claude links your copy
to where it came from. Your own folder stays as it is until you say to install over it.

You can also start it by name with `/compostskills:remix`.

## What it runs, fetches and writes

- **The plugin** is one text file that Claude reads. It has no scripts, hooks or servers. It collects
  nothing and sends nothing.
- **The tool**, when Claude runs it, uses your own git to download the GitHub repos you name, and to
  check them for changes later. It has no account and no tracking, and it doesn't run the skills it
  downloads. The exception is its `fit` command, which tries a skill on your own tasks. That runs
  Claude Code many times, on your plan or your money, so Claude leaves it alone unless you ask for it
  by name.
- **To update the tool**, newer versions have `compostskills update`, which downloads the newest
  compostskills with the uv or pipx you installed it with. Claude runs it only when you ask.
- **On your computer**, the tool keeps its copies in `~/.compostskills`, or the folder you name in
  `COMPOSTSKILLS_HOME`. It writes to a skills folder only when you install a remix there. When it
  replaces something of yours, because you said to, it keeps a snapshot first.

A skill is instructions your agent will follow, so read one before you install it. compostskills
doesn't judge whether a skill is safe. Its
[security page](https://github.com/JoshuaOliphant/compostskills/blob/main/SECURITY.md) says what it
checks and what it doesn't.

## Help

Questions and problems go in the
[issues](https://github.com/JoshuaOliphant/compostskills/issues). MIT license.
