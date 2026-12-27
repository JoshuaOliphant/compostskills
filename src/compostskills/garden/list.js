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
    parts.append(entry(plant, p, n));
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
    const open = !all.every((row) => row.open);
    all.forEach((row, n) => {
      if (open) tell(row, plant, n);
      row.open = open;
    });
    button.textContent = open ? "Close every part" : "Open every part";
  });
  return button;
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

// Only the parts of one kind

const counts = Object.keys(WHOSE).map((whose) => [whose, said.flat().filter((p) => p.whose === whose).length]);
const sorts = make("div", "", "choice");
sorts.setAttribute("role", "group");
sorts.setAttribute("aria-label", "Which parts to list");
const sortings = [["", "All parts"], ...counts.filter(([, n]) => n).map(([w, n]) => [w, `${WHOSE[w]} (${n})`])]
  .map(([whose, name]) => {
    const button = make("button", name);
    button.type = "button";
    button.dataset.whose = whose;
    button.addEventListener("click", () => sort(whose));
    return button;
  });
sorts.append(...sortings);
list.prepend(sorts);

function sort(whose) {
  if (whose) list.dataset.only = whose;
  else delete list.dataset.only;
  for (const b of sortings) b.setAttribute("aria-pressed", String(b.dataset.whose === whose));
  rows.forEach((row, plant) => {
    row.hidden = Boolean(whose) && !said[plant].some((p) => p.whose === whose);
    row.open = Boolean(whose) && !row.hidden;
    if (row.open) fill(plant);
  });
  for (const source of list.querySelectorAll(".source")) {
    source.hidden = !source.querySelector(".skill:not([hidden])");
  }
}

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
  const only = list.dataset.only;
  if (only && said[plant][number]?.whose !== only) sort("");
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
sort("");
let before = null;
try {
  before = localStorage.getItem(VIEW);
} catch {}
view(before === "list" ? "list" : "garden");
