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
  frond-mist: "#d8dfcf"
  stamp: "#5b3f87"
  stamp-deep: "#452f69"
  stamp-press: "#38265a"
  add: "#2f5a2a"
  del: "#8a3a2c"
typography:
  display:
    fontFamily: "Bricolage Grotesque, ui-sans-serif, sans-serif"
    fontSize: "clamp(2.3rem, 4.6vw, 3.9rem)"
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
and the repo cover are drawn as one herbarium sheet. `website/styles.css` holds the tokens and
`scripts/cover.py` draws the plant.

## Colors

Color carries meaning. Olive (`frond`) is what came with the skill. Violet (`stamp`) is the
person's own: their sections, their rulings, and the action we ask them to take. An edited section
is half of each. Nothing else on the page is violet except links and the focus ring. `cabinet` is
the page, `board` the sheet, `slip` anything laid on the sheet.

## Typography

Bricolage Grotesque for everything a person reads. Monospace only for real commands and real output.

## Elevation & Depth

Paper on paper: soft shadows that fall downward, small ones under tape and labels, larger under
slips and the sheet. Slips sit a degree or less off square.

## Components

- **Frond:** the mark at small sizes, always with one violet leaflet. The specimen at large sizes,
  a sword fern with three violet leaflets. Never recolor the leaflets for decoration.
- **Leaflet:** the key to the frond's colors, in the lineage section.
- **Slip:** real or example output, never marketing copy.
- **Label:** short facts in name and value rows, with an ink-soft border.
- **Tape:** holds something down at an edge. One or two strips, never as an accent.
- **Stamp:** a ruling (adopt, adapt, ignore) in capitals, tilted, violet.

## Do's and Don'ts

- Do keep the cover's words the same as the page's headline.
- Do write a sentence with the words from `CONTEXT.md`, and no git words.
- Don't add a second plant, a photo, or an icon set. The fern is the only picture.
