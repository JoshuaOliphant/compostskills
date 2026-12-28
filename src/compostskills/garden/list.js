// The same skills as a plain list: each source, its skills, and every part of a skill to open and
// read

const WHOSE = { upstream: "Came with it", changed: "You edited", yours: "You wrote", gone: "Left out" };
const list = $("list");
const main = document.querySelector("main");
let read = null; // what was opened last: a skill and its part's number, or -1 for the skill itself
const rows = plants.map(({ node }, plant) => {
  const row = make("details", "", "skill");
  const summary = document.createElement("summary");
  const name = document.createElement("span");
  name.append(make("b", node.dataset.name), " ", make("small", node.dataset.said));
  summary.append(name);
  row.append(summary);
  summary.addEventListener("click", (event) => {
    fill(plant); // before it opens, so it opens whole
    if (!row.open) {
      read = [plant, -1];
      return;
    }
    // Its name stays at the top while it is read, so closing it from there goes back to where it is
    event.preventDefault();
    row.open = false;
    if (row.getBoundingClientRect().top < parseFloat(getComputedStyle(row).scrollMarginTop)) row.scrollIntoView();
  });
  return row;
});

// A skill's parts are put in when it is first opened
function fill(plant) {
  const row = rows[plant];
  if (row.children.length > 1) return;
  const parts = make("div", "", "parts");
  if (!said[plant].length) parts.append(make("p", "It has no text.", "note"));
  let inFiles = false;
  said[plant].forEach((p, n) => {
    if (p.file !== undefined && !inFiles) {
      inFiles = true;
      parts.append(make("h3", "Files"));
    }
    const row = entry(plant, p, n);
    row.hidden = !shows(plant, n);
    parts.append(row);
  });
  if (said[plant].length > 1) parts.prepend(everyPart(plant));
  row.append(parts);
}

// Opens a whole skill, to read it from its first word to its last or to search it
function everyPart(plant) {
  const button = make("button", "Open every part", "every");
  button.type = "button";
  button.addEventListener("click", () => {
    const all = [...rows[plant].querySelectorAll(".one")];
    const open = !all.every((row) => row.open || row.hidden);
    all.forEach((row, n) => {
      if (row.hidden) return;
      if (open) tell(row, plant, n);
      row.open = open;
    });
  });
  rows[plant].addEventListener("toggle", () => nameEvery(plant), true);
  return button;
}
function nameEvery(plant) {
  const button = rows[plant].querySelector(".every");
  const closed = rows[plant].querySelector(".one:not([open], [hidden])");
  if (button) button.textContent = closed ? "Open every part" : "Close every part";
}

function entry(plant, p, n) {
  const row = make("details", "", "one");
  row.dataset.owner = p.whose;
  row.dataset.deep = Math.min(p.deep ?? 0, 4);
  const summary = document.createElement("summary");
  const count = p.words === undefined ? "" : `${p.words.toLocaleString("en")} word${p.words === 1 ? "" : "s"}`;
  summary.append(make("span", p.file ?? p.what), " ", make("small", count), " ", make("em", WHOSE[p.whose]));
  row.append(summary);
  summary.addEventListener("click", () => {
    tell(row, plant, n);
    if (!row.open) read = [plant, n];
  });
  return row;
}

function tell(row, plant, n) {
  if (row.children.length > 1) return;
  const words = make("div", "", "says");
  words.append(...wordsOf(plant, [n]));
  row.append(words);
  const to = make("button", "", "to");
  to.type = "button";
  to.hidden = true;
  to.addEventListener("click", () => {
    const [, first] = firstIn(row);
    aside(first);
    scrollBy({ top: first.getBoundingClientRect().top - innerHeight / 3, behavior: still.matches ? "auto" : "smooth" });
  });
  words.addEventListener("click", (event) => {
    if (event.target.closest(".choice")) lead(row);
  });
  words.prepend(to);
}

// Where the first match in an open part is or, with no search, the first change
function firstIn(row) {
  if (sought) {
    const [match] = [...row.querySelectorAll(".words")].filter((text) => text.checkVisibility()).flatMap(matchesIn);
    return ["Go to the first match", match];
  }
  const mark = [...row.querySelectorAll("mark,del")].find((one) => one.checkVisibility());
  return ["Go to the change", mark];
}

// Offer the way there, unless it can be seen now or stands right under the part's name
function lead(row) {
  const to = row.querySelector(".to");
  if (!to) return;
  const [name, first] = firstIn(row);
  to.textContent = name;
  const near = row.getBoundingClientRect().top + 100;
  to.hidden = !first || !wayTo(first, { top: 0, bottom: Math.max(innerHeight, near) });
}

let first = 0;
for (const bed of beds.children) {
  const source = make("section", "", "source");
  const [title, under] = bed.querySelector(".sign").children;
  source.append(make("h2", title.textContent), make("p", under.textContent));
  const count = bed.querySelectorAll(".plant").length;
  source.append(...rows.slice(first, first + count));
  first += count;
  list.append(source);
}

// Only the parts of one kind, or that hold some words, or both

let kind = "";
let sought = null; // a pattern for the words
let openBefore = { search: [], kind: [] }; // what was open when each of the two was first asked for
let kindBefore = ""; // the kind that was pressed when the search began

const textOf = (p) => (p.says ? p.says.blocks.map(([, ...runs]) => runs.join("")).join("\n") : "");
const holds = (p) => [p.file ?? p.what, textOf(p)].some((text) => text.search(sought) >= 0);
function shows(plant, n) {
  const p = said[plant][n];
  return Boolean(p) && (!kind || p.whose === kind) && (!sought || holds(p));
}

const every = said.flat();
const count = (whose) => every.filter((p) => p.whose === whose && (!sought || holds(p))).length;
const sorts = make("div", "", "choice");
sorts.setAttribute("role", "group");
sorts.setAttribute("aria-label", "Which parts to list");
const sortings = ["", ...Object.keys(WHOSE).filter(count)]
  .map((whose) => {
    const button = make("button", "All parts");
    button.type = "button";
    button.dataset.whose = whose;
    button.addEventListener("click", () => narrow(whose, field.value));
    return button;
  });
sorts.append(...sortings);

const search = make("div", "", "search");
const label = make("label", "Search every part");
const field = make("input");
field.type = "search";
field.id = label.htmlFor = "words-sought";
field.autocomplete = "off";
field.addEventListener("input", () => narrow(kind, field.value));
const found = make("p");
found.setAttribute("role", "status");
const clear = make("button", "Clear the search");
clear.type = "button";
clear.addEventListener("click", () => {
  narrow(kind, "");
  field.focus();
});
search.append(label, field);
const result = make("div", "", "found");
result.append(found, clear);
list.prepend(search, sorts, result);

function narrow(whose, words) {
  const was = { kind, sought };
  const open = () => [...list.querySelectorAll("details[open]")];
  words = words.trim();
  if (words && !was.sought) {
    openBefore.search = open();
    kindBefore = was.kind;
  }
  if (whose && !was.kind && !(was.sought && kindBefore)) openBefore.kind = was.sought ? openBefore.search : open();
  kind = whose;
  sought = words ? new RegExp(words.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&").replace(/\s+/g, "\\s+"), "giu") : null;
  if (!words && was.sought) field.value = "";

  for (const b of sortings) {
    b.setAttribute("aria-pressed", String(b.dataset.whose === kind));
    if (b.dataset.whose) b.textContent = `${WHOSE[b.dataset.whose]} (${count(b.dataset.whose)})`;
  }
  const some = Boolean(kind || sought);
  list.classList.toggle("some", some);
  let parts = 0, skills = 0;
  rows.forEach((row, plant) => {
    const shown = said[plant].map((_, n) => shows(plant, n));
    const count = shown.filter(Boolean).length;
    row.hidden = some && !count;
    row.open = some && Boolean(count);
    if (row.open) fill(plant);
    row.querySelectorAll(".one").forEach((one, n) => (one.hidden = !shown[n]));
    nameEvery(plant);
    parts += count;
    skills += Boolean(count);
  });
  for (const source of list.querySelectorAll(".source")) {
    source.hidden = !source.querySelector(".skill:not([hidden])");
  }
  if (was.sought && !sought && kind === kindBefore) {
    const before = new Set(openBefore.search);
    for (const row of list.querySelectorAll("details")) row.open = before.has(row);
  } else if (!some) {
    for (const row of rows) row.open = openBefore.kind.includes(row);
  }

  result.hidden = !sought;
  clear.hidden = parts > 0;
  const many = (n, what) => `${n.toLocaleString("en")} ${what}${n === 1 ? "" : "s"}`;
  const among = kind ? `Nothing under “${WHOSE[kind]}”` : "Nothing";
  found.textContent = !sought ? ""
    : parts ? `${many(parts, "part")} in ${many(skills, "skill")} ${parts === 1 ? "holds" : "hold"} “${words}”.`
      : `${among} holds “${words}”.`;
  for (const row of list.querySelectorAll(".one[open]")) opened.add(row);
  underlineSoon();
}

// Every match in the parts that are open, underlined without a change to what is there
function underline() {
  if (!globalThis.CSS?.highlights) return;
  const ranges = [];
  for (const text of sought ? list.querySelectorAll(".one[open]:not([hidden]) :is(.words, summary > span)") : []) {
    if (!text.closest("[hidden]")) ranges.push(...matchesIn(text));
  }
  CSS.highlights.set("found", new Highlight(...ranges));
}
function matchesIn(text) {
  const nodes = [], walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
  for (let at = 0; walker.nextNode(); at += walker.currentNode.length) nodes.push([at, walker.currentNode]);
  let i = 0;
  const place = (at) => {
    while (nodes[i + 1]?.[0] < at) i++;
    return [nodes[i][1], at - nodes[i][0]];
  };
  return [...text.textContent.matchAll(sought)].map((match) => {
    const range = new Range();
    range.setStart(...place(match.index));
    range.setEnd(...place(match.index + match[0].length));
    return range;
  });
}
let due = 0; // many rows can open at once
const opened = new Set();
function underlineSoon() {
  cancelAnimationFrame(due);
  due = requestAnimationFrame(() => {
    underline();
    opened.forEach(lead);
    opened.clear();
  });
}
list.addEventListener("toggle", ({ target }) => {
  if (target.open) for (const row of [target, ...target.querySelectorAll(".one[open]")]) opened.add(row);
  underlineSoon();
}, true);

// Going from one view to the other keeps what the person was looking at

const VIEW = "compostskills-view";
const places = { garden: 0, list: 0 }; // how far down each was

function view(name) {
  const was = main.dataset.view;
  if (was) places[was] = scrollY;
  main.dataset.view = name;
  const plain = name === "list";
  list.hidden = !plain;
  for (const node of [beds, slip, $("find"), $("heap"), $("read"), $("to-heap")]) node.hidden = plain;
  for (const b of $("views").children) b.setAttribute("aria-pressed", String(b.dataset.view === name));
  document.title = plain ? "Your skills" : "Your garden";
  if (!was || was === name) return;
  try {
    localStorage.setItem(VIEW, name);
  } catch {} // a browser that keeps nothing for this page starts in the garden each time
  scrollTo(0, places[name]);
  if (plain) toList();
  else toGarden();
}

const markOf = ([plant, number]) =>
  plants[plant].parts.findIndex((m) => m.dataset.parts.split(" ").includes(String(number)));

function toList() {
  if (chosen < 0) {
    read = null; // it was let go of in the garden
    return;
  }
  // of the parts that share a cut stem, the one that was open before, or else the first
  const same = read && read[0] === chosen && markOf(read) === at;
  if (!same) read = [chosen, at < 0 ? -1 : +plants[chosen].parts[at].dataset.parts.split(" ")[0]];
  const [plant, number] = read;
  if ((kind || sought) && !shows(plant, number)) narrow("", "");
  const row = rows[plant];
  fill(plant);
  row.open = true;
  const part = row.querySelectorAll(".one")[number];
  if (part) {
    tell(part, plant, number);
    part.open = true;
  }
  (part ?? row).scrollIntoView();
  (part ?? row).querySelector("summary").focus({ preventScroll: true });
}

for (const link of document.querySelectorAll("#heap a")) {
  link.addEventListener("click", () => (read = [plantOf(link), +link.dataset.part]));
}

function toGarden() {
  wear();
  if (!read) return;
  choose(read[0], markOf(read));
  plants[chosen].svg.focus({ preventScroll: true });
  bring();
}

for (const b of $("views").children) b.addEventListener("click", () => view(b.dataset.view));
$("to-list").addEventListener("click", () => view("list"));
$("views").hidden = false;
narrow("", "");
let before = null;
try {
  before = localStorage.getItem(VIEW);
} catch {}
view(before === "list" ? "list" : "garden");
