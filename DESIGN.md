---
name: compostskills
description: A herbarium sheet for agent skills. Your copy is mounted, and later changes arrive as slips.
colors:
  cabinet: "#e6e8e0"
  board: "#f6f6f1"
  slip: "#fbfbf7"
  hair: "#c9ccbf"
  tape: "#ded6ba"
  ink: "#1d261d"
  ink-soft: "#4d5749"
  frond: "#5d7343"
  frond-deep: "#3a4f30"
  frond-pale: "#a9b98f"
  stamp: "#5b3f87"
  stamp-deep: "#452f69"
  stamp-press: "#38265a"
  add: "#2f5a2a"
  del: "#8a3a2c"
  page-bg: "#ffffff"
  page-pane: "#f5f6f3"
  page-ink: "#1c211c"
  page-ink-soft: "#565e55"
  page-line: "#dfe2dc"
  page-edge: "#7f887d"
  page-picked: "#e2e6de"
  page-kept: "#858d82"
  page-put-in: "#e9e1f6"
  page-taken-out: "#f9e4de"
  page-sought: "#ffe28a"
typography:
  display:
    fontFamily: "Bricolage Grotesque, ui-sans-serif, sans-serif"
    fontSize: "clamp(2.3rem, 4.2vw, 3.6rem)"
    fontWeight: 700
    lineHeight: 1.02
    letterSpacing: "-0.035em"
  title:
    fontFamily: "Bricolage Grotesque, ui-sans-serif, sans-serif"
    fontSize: "clamp(1.7rem, 3vw, 2.4rem)"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.03em"
  lead:
    fontSize: "1.2rem"
  body:
    fontFamily: "Bricolage Grotesque, ui-sans-serif, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.6
  small:
    fontSize: "0.95rem"
  page-title:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Helvetica Neue, sans-serif"
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1.2
  page-skill:
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.2
  page-body:
    fontSize: "15px"
    lineHeight: 1.45
  page-small:
    fontSize: "13px"
  caption:
    fontSize: "0.85rem"
  slip:
    fontSize: "0.8rem"
  command:
    fontFamily: "ui-monospace, SF Mono, Cascadia Code, Menlo, Consolas, monospace"
    fontSize: "1rem"
rounded:
  focus: "2px"
  command: "4px"
  control: "6px"
components:
  button-copy:
    backgroundColor: "{colors.stamp}"
    textColor: "{colors.board}"
    rounded: "{rounded.control}"
---

## Overview

A pressed plant is mounted on a sheet with its collection label, and later botanists add slips
beside it without touching the plant. That is what compostskills does with a skill, so the website
and the repo cover are drawn as one herbarium sheet. `website/styles.css` holds the tokens,
and `scripts/cover.py` draws the cover's plant. The page that `compostskills view` saves is something
else, with a section of its own at the end.

## Colors

Color carries meaning. Olive (`frond`) is what came with the skill. Violet (`stamp`) is the
person's own: their sections, their rulings, the parts of a command they swap for their own words,
and the action we ask them to take. An edited section is half of each. Nothing else on the page is
violet except links and the focus ring. Say what violet means where it shows, with a word or a
leaflet beside it, so nobody has to know the key first. `cabinet` is
the page, `board` the sheet, `slip` anything laid on the sheet.

## Typography

Bricolage Grotesque for everything a person reads. "Bricolage Fallback" is Arial resized to match
it, shown only until the font arrives. Monospace only for real commands and real output.
Output wraps with a hanging indent, one line of output to a line of the slip.

## Elevation & Depth

Paper on paper: soft shadows that fall downward, small ones under tape and labels, larger under
slips and the sheet. Slips sit a degree or two off square.

## Components

- **Frond:** the mark at small sizes, always with one violet leaflet. The specimen at large sizes,
  a sword fern. On the cover it has three violet leaflets; on the website it has one half violet
  and one violet, to match the skill mounted beside it. Never recolor the leaflets for decoration.
- **Leaflet:** the key to the frond's colors, in the lineage section, on each row of lineage output,
  and beside the parts of the mounted skill that are the person's.
- **Slip:** real or example output, never marketing copy.
- **Label:** short facts in name and value rows, with an ink-soft border. The promises are one large
  label on the dark back of the cabinet.
- **Ledger:** the five steps, ruled in columns like an accession book: number, what happened, what
  was typed.
- **Command:** a row in monospace with a quiet Copy at its end. Violet Copy is only for the first
  command.
- **Tape:** holds something down at an edge. Never as an accent.
- **Stamp:** a ruling (adopt, adapt, ignore) in capitals, tilted, violet. On a slip it has the
  bottom edge to itself, so it never covers output.

## Do's and Don'ts

- Do keep the cover's words the same as the page's headline.
- Do write a sentence with the words from `CONTEXT.md`, and no git words. "Why not fork it?" is the one
  exception: it answers a question the reader asks in git's words.
- Don't add a second plant, a photo, or an icon set to the website, the cover or the small mark. The
  pressed fern is their only picture.

## The page of a person's skills

`compostskills view` saves a page for engineers who keep edited skills. It is a tool to read with: no
drawing, no sheet, no paper. `src/compostskills/view/` holds its style and scripts. It uses the
system's own typeface, so it carries no font, and follows the system's light or dark.

- **The parts come first.** Every part of a skill has a row, in the order it is read, with a label
  that says whose it is. What only the original has keeps its place among the others, and its
  text is one press away.
- **Words say it, color says it again.** "You edited" is ink on pale violet, "You wrote" is white on
  violet, "Original only" is a brick outline, "Came with it" is plain. Violet is the person's here as
  on the sheet, and nothing else on the page is violet: what is picked or pressed is gray or ink.
- **Never say the original's words are gone.** The page matches part by part, and a person or an agent
  often rewords a part under another heading. Say "Original only", and that what it says may still be
  there.
- **Two panes:** the list and one skill, each scrolling by itself, from 860 pixels. Under that one
  shows at a time, and the browser's own way back works.
- **The list counts parts, not words:** edited, wrote, original only, and nothing where there is none.
  The bar of words is in a skill's own view. A person's skills are ordered by how much they changed.
- **Two versions:** side by side where there is room, one under the other where there isn't. A phone
  starts on the person's version, with a button for each. What the
  person put in is tinted violet; what they took out is tinted red and struck through. A part written
  nearly anew has no marks, and says so.
- **A part's words:** every character stays, markup too, but the markup is fainter and what it does
  shows: bold is bold. Code and tables stand in monospace, and a wide table scrolls in its own box.
- **Keys:** each thing the keys do has a button too. The keys are listed at a skill's foot.
- **No score:** no praise for more edits, no percent, no streaks. A skill left as it came is fine.

What each value is for on the page:

| Value | For |
|---|---|
| `page-bg`, `page-pane` | the page; the list's head, a row under the mouse, code and tables |
| `page-ink`, `page-ink-soft` | text, a pressed control and the focus ring; quieter text and markup |
| `page-line`, `page-edge` | rules between rows; the border of the search and of what is picked, 3:1 |
| `page-picked` | the skill picked in the list |
| `page-kept`, `stamp`, `del` | in the bar: words kept, the person's, and only in the original |
| `page-put-in`, `page-taken-out` | behind words the person put in, and took out |
| `page-sought` | behind a match in the search; the one gone to is orange |
| `page-title`, `page-skill`, `page-body`, `page-small` | the page's name; a skill's name; text and rows; counts, labels and licenses |
| 2px, 4px, 6px corners | marked words; labels and code; controls |

The dark values are in `page.css`, one for each of these.
