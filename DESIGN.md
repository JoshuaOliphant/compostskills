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
  sky: "#e2ebee"
  horizon: "#e9eedd"
  grass: "#dfe6cd"
  soil: "#3b2d1d"
  heap: "#4a3a28"
  heap-line: "#6d5a40"
  bed-board: "#b8955f"
  bed-board-lit: "#cfae78"
  bed-board-shade: "#8f7044"
  on-wood: "#2b2415"
  tag: "#fbf4e0"
  tag-heap: "#e9dcb8"
  edge: "#7f8a75"
  words-yours: "#f7e3a0"
  words-taken-out: "#f3ddd3"
  words-sought: "#e6def2"
  focus-on-soil: "#cdb9ee"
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
  garden-title:
    fontSize: "clamp(2.1rem, 4.4vw, 3.2rem)"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.03em"
  garden-heading:
    fontSize: "1.4rem"
  garden-control:
    fontSize: "1rem"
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
and `scripts/cover.py` draws the cover's plant. What `compostskills garden` draws is something else,
with a section of its own at the end.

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
  pressed fern is their only picture. The garden below is a page of its own: neither goes in the
  other's place until that is decided.

## The garden

`compostskills garden` draws a person's remixes as vegetables in raised beds. It isn't the sheet: it
is out of doors, under a pale sky that turns to grass, with dark soil and boards. It shares the
typeface, the ink and the slip. `src/compostskills/garden/` holds its drawings, style and script.

- **Shape says it, color says it again.** A leaf came with the skill. A flower on its leaf is a part
  the person edited. A fruit is one they wrote. A cut stem, with a pale end, is one their skill
  leaves out. Each reads in gray. Leaves and stems are green on every plant. The sheet's olive and
  violet mean nothing here: a purple fruit is only the color of a pea pod or an eggplant.
- **Nothing else may look like one of the four.** A stem ends in a small closed bud, or on a pea in
  tendrils, never in leaves. When a first-time reader gets a mark wrong, change the drawing, not the
  length of the key.
- **Four vegetables:** tomato (yellow, red), pea (pink, purple), pepper (white, orange), eggplant
  (lilac, purple). One to a bed, always in that order.
- **Bed:** soil and one board to a row, name tags on the board, and a sign above with the source and
  its license. Every plant on a screen is drawn at one scale, and stands in its soil.
- **Bar:** Find a plant and the Garden and List switch, at the top wherever the page is scrolled to.
  Once the garden passes behind them they stand on a band of the slip's color. They scroll away with
  the page in a window under 600 pixels high.
- **Key:** always at the bottom while the garden is in view, drawn as the vegetable in view. The slip
  takes its place while a part is chosen, with the part's own words under its name. It is one height
  for every part, and fades at its lower edge while there is more below. Along its foot are the way
  out, a way to a change that is out of view, and which part this is of how many: the plant's or,
  with a kind lit, all of that kind.
- **A part's words:** every character stays, markup too, but the markup is fainter and what it does
  shows: bold is bold. Code and tables stand in monospace on `cabinet`, and a wide table scrolls in
  its own box. In an edited part the person's words have the flower's yellow behind them. Under "As
  it came", the words they took out are struck through as well as tinted.
- **Pointing:** the part a click would choose has an ink rim. The focus ring is a violet line and a
  light one, so that one of them shows on grass, soil and board.
- **List:** the same skills with no drawing, for whoever wants to read or look something up. Plain
  rows on the slip's color, one to a part, each with whose it is in words. The switch is in the same
  corner in both views, and changing over keeps what was being read.
- **Compost heap:** a bin with a dry leaf for each part left out, up to forty. Say "left out",
  never "deleted" or "lost", and never call it waste.
- **No game and no dashboard:** no watering, wilting, streaks or praise for more fruit. A plant that
  is all leaves is a healthy plant. The page itself counts only skills and parts on the heap; other
  counts wait on the slip until a plant or a part is picked.

What each value is for in the garden:

| Value | For |
|---|---|
| `sky`, `horizon`, `grass` | the page behind the beds, from the top down |
| `soil` | the strip plants stand in, and past the page's end |
| `bed-board`, `bed-board-lit`, `bed-board-shade` | the board and the sign, their upper edge, their lower edge and posts |
| `tag`, `on-wood` | a name tag, and text on tags and signs; `tag` is also the text on the heap |
| `heap`, `heap-line`, `tag-heap` | the compost heap, its rules, its tag and quieter text |
| `slip`, `hair` | the slip, the list and the foot, and the rules between rows |
| `edge` | the border of anything to press or type in, 3:1 on the slip |
| `cabinet` | a pressed control, code and tables |
| `ink`, `ink-soft` | text, and quieter text and markup |
| `words-yours`, `words-taken-out` with `del` | what the person put in, and what they took out |
| `words-sought` | behind a match in the list's search |
| `frond-deep` | the label "You wrote" in the list |
| `stamp`, `focus-on-soil` | the focus ring, and the ring on the heap |
| `garden-title`, `garden-heading`, `lead` | the page's title; a section, a source in the list and the arrows; a sign, a skill and what was chosen |
| `body`, `garden-control`, `small` | text; tags, controls and counts; licenses, code and the key on a phone |
| 2px, 4px, 6px corners | marked words; wood, tags, labels and code; controls |

The colors of the vegetables are in `vegetables.py`. The pepper's white petals have an outline of 3:1
on the grass.
