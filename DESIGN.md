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
`scripts/cover.py` draws the cover's plant, and `src/compostskills/fern.py` draws a skill's own.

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
- **A skill's own fern:** the same plant, a sword fern, drawn by `compostskills fern` from that
  skill's sections. Its colors say only whose words each part holds. A leaflet with the person's
  words carries spores, one row when half is theirs and two when all of it is, so it reads without
  color. The cover, the mark and the website keep their leaflets as they are.
- **Gully:** a person's own ferns together, on the page `compostskills fern` saves: the same plant
  many times over, all at one scale, on three flat banks above a stream. Each keeps its place when
  another is added, so it is somewhere to come back to. A picked fern comes forward and the rest
  fade; the slip under the gully says what a leaflet is. No numbers on ferns, and nothing in the
  scene but ferns, ground and water. `src/compostskills/gully/` holds its style, script and
  typeface.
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
- Don't add a second plant, a photo, or an icon set. The fern is the only picture, a skill's own included.
