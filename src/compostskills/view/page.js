// The page: the skills on one side, the one picked on the other, part by part

const WHOSE = { changed: "You edited", yours: "You wrote", gone: "Original only", upstream: "Came with it" };
const GROUPS = { changed: "You changed", yours: "You wrote", upstream: "Just as they came" };
const HOW = { both: "Both", now: "Your version", before: "As it came" };
const num = (n) => n.toLocaleString("en");
const many = (n, what) => `${num(n)} ${what}${n === 1 ? "" : "s"}`;
const wide = matchMedia("(min-width: 860px)"); // room for the list and a skill beside each other
const page = document.body;
const detail = $("detail");
const field = $("q");

const flat = (says) => (says ? says.blocks.map(([, ...runs]) => runs.join("")).join("\n") : "");
const counted = (words) => words.match(/[\p{L}\p{N}_]+/gu)?.length ?? 0; // as the command counts them
// How many words only this one of two versions has
const apart = ({ blocks }) =>
  blocks.reduce((sum, [, ...runs]) => sum + runs.reduce((n, words, i) => n + (i % 2 ? counted(words) : 0), 0), 0);

const skills = JSON.parse($("skills").textContent);
const taken = new Set();
for (const s of skills) {
  // Its name in the page's address. Two names can come to the same letters there.
  let slug = `skill-${s.name.replace(/[^A-Za-z0-9]+/g, "-")}`;
  while (taken.has(slug)) slug += "-2";
  taken.add(slug);
  s.address = `#${slug}`;
  s.keep = s.put = s.took = 0; // in words
  for (const p of s.parts) {
    const words = p.words ?? 0;
    p.text = flat(p.says);
    p.original = [p.was ?? "", flat(p.before)].join("\n");
    if (p.before) {
      p.plus ??= apart(p.says);
      p.minus ??= apart(p.before);
      s.put += p.plus;
      s.took += p.minus;
      s.keep += Math.max(0, words - p.plus);
    } else if (p.whose === "yours" || p.whose === "changed") s.put += words; // its original isn't text
    else if (p.whose === "gone") s.took += words;
    else s.keep += words;
  }
}

let kind = ""; // whose parts to show, or "" for all
let sought = null; // a pattern for the words
let picked = null;
let how = wide.matches ? "both" : "now";

const hit = (text) => text.search(sought) >= 0;
const named = (s) => Boolean(sought) && hit(s.name);
const holds = (p) => hit(p.what) || hit(p.text) || hit(p.original);
const ofKind = (s) => s.parts.filter((p) => !kind || p.whose === kind);
const found = (s) => ofKind(s).filter((p) => !sought || holds(p));
// The parts to show: all of a skill whose name holds the words
const partsOf = (s) => (named(s) ? ofKind(s) : found(s));
// How many of its parts aren't as they came, with a skill all of the person's own as none
const made = (s) => (s.group === "changed" ? s.parts.filter((p) => p.whose !== "upstream").length : 0);
const shows = (s) => partsOf(s).length > 0 || (!kind && (!sought || named(s)));

function press(words, does, kind = "press") {
  const button = make("button", words, kind);
  button.type = "button";
  button.addEventListener("click", does);
  return button;
}
function icon(path) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
  node.setAttribute("viewBox", "0 0 12 12");
  node.setAttribute("aria-hidden", "true");
  line.setAttribute("d", path);
  node.append(line);
  return node;
}

// The list

function row(s) {
  const a = make("a", "", "row");
  a.href = s.address;
  const name = make("bdi", s.name);
  a.append(name);
  if (kind || sought) name.append(" ", make("small", many(partsOf(s).length, "part")));
  const said = [];
  for (const [whose, words] of [["changed", "edited"], ["yours", "written"], ["gone", "only in the original"]]) {
    const n = s.parts.filter((p) => p.whose === whose).length;
    const node = make("span", n ? num(n) : "", `n ${whose}`);
    node.setAttribute("aria-hidden", "true");
    a.append(node);
    if (n) said.push(`${many(n, "part")} ${words}`);
  }
  a.append(make("span", `, ${said.join(", ") || "nothing changed"}`, "unseen"));
  a.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey) return; // a tab of its own
    event.preventDefault();
    pick(s);
    if (!wide.matches) read(true);
    else if (!event.detail) detail.focus({ preventScroll: true }); // by Enter: on to its parts
  });
  s.row = a;
  return a;
}

function drawList() {
  const on = skills.find((s) => s.row && s.row === document.activeElement); // the row with the focus
  const by = $("by").value;
  const groups = new Map(by === "change" ? Object.values(GROUPS).map((title) => [title, []]) : []);
  for (const s of skills) {
    s.row = null;
    if (!shows(s)) continue;
    const title = by === "change" ? GROUPS[s.group] : s.source;
    if (!groups.has(title)) groups.set(title, []);
    groups.get(title).push(s);
  }
  const shown = [];
  $("rows").replaceChildren();
  for (const [title, some] of groups) {
    if (!some.length) continue;
    if (by === "change") some.sort((a, b) => made(b) - made(a) || a.name.localeCompare(b.name));
    shown.push(...some);
    const group = make("section"), head = make("h2", title), list = make("ul");
    head.append(" ", make("small", by === "change" ? many(some.length, "skill") : some[0].credit));
    list.append(...some.map((s) => {
      const item = make("li");
      item.append(row(s));
      return item;
    }));
    group.append(head, list);
    $("rows").append(group);
  }
  $("none").hidden = shown.length > 0;
  const among = kind ? ` under “${WHOSE[kind]}”` : "";
  const cut = skills.some((s) => s.parts.some((p) => p.says?.cut || p.before?.cut));
  $("none").firstElementChild.textContent = !sought ? `Nothing is${among}.`
    : `Nothing${among} holds “${field.value.trim()}”.${cut ? " Only the start of very long parts is searched." : ""}`;
  current();
  on?.row?.focus({ preventScroll: true });
  return shown;
}

function current() {
  for (const s of skills) s.row?.removeAttribute("aria-current");
  picked?.row?.setAttribute("aria-current", "true");
}

// The skill picked

// How much of its words are the person's: kept, put in, and in the original alone
function bar(s) {
  const node = make("div", "", "bar"), key = make("p", "", "key small");
  const all = s.keep + s.put + s.took;
  node.setAttribute("aria-hidden", "true");
  for (const [what, words] of [["keep", "kept from the original"], ["put", "of yours"], ["took", "only in the original"]]) {
    if (!s[what]) continue;
    const bit = make("i", "", what), one = make("span", "", what);
    bit.style.flexGrow = s[what] / all;
    node.append(bit);
    one.append(make("i"), `${many(s[what], "word")} ${words}`);
    key.append(one);
  }
  return [node, key];
}

function counts(p) {
  const node = make("span", "", "counts");
  if (p.plus === undefined) node.textContent = p.words === undefined ? "" : many(p.words, "word");
  else node.append(make("span", `+${num(p.plus)}`, "plus"), " ", make("span", `−${num(p.minus)}`, "minus"),
    make("span", " words", "unseen"));
  return node;
}

function part(p) {
  const node = make("details", "", p.file ? "part file" : "part");
  node.dataset.whose = p.whose;
  node.dataset.deep = Math.min(p.deep ?? 0, 4);
  node.its = p;
  const top = make("summary"), name = make("span", p.what, "name");
  if (sought) {
    const mine = hit(p.text), text = mine ? p.text : p.original, at = text.search(sought);
    if (at >= 0) {
      const from = Math.max(0, at - 30);
      const said = `${from ? "…" : ""}${text.slice(from, at + 130).replace(/\s+/g, " ").trim()}`;
      name.append(make("span", mine ? said : `As it came: ${said}`, "bit"));
    }
  }
  top.append(icon("M4 2l4 4-4 4"), name, counts(p), make("span", WHOSE[p.whose], "whose"));
  node.append(top);
  top.addEventListener("click", () => fill(node)); // before it opens, so it opens whole
  node.addEventListener("toggle", () => {
    if (!sought && !kind && node.isConnected) picked.open[node.open ? "add" : "delete"](p);
    nameAll();
    if (node.open) highlight();
    settle();
  });
  return node;
}

function fill(node) {
  if (node.children.length > 1) return;
  const p = node.its, says = make("div", "", "says");
  node.append(says);
  if (!p.before) {
    if (p.whose === "gone") {
      says.append(make("p", "No part of your version matches this one. What it says may still be there, in other words, in another part.", "note"));
    }
    if (p.whose === "changed" && p.says) says.append(make("p", "Its original isn't text, so there is nothing to compare it with.", "note"));
    says.append(...spelled(p));
    return;
  }
  const two = edited(p);
  if (two.alone) {
    says.append(...two.notes(), ...two.now());
    return;
  }
  // Only the version not shown holds what is searched for: show that one, until another is asked for
  const other = { now: "before", before: "now" }[how];
  const texts = { now: p.text, before: p.original };
  let only = sought && other && !hit(texts[how]) && hit(texts[other]) ? other : "";
  const choice = make("div", "", "how"), shown = make("div");
  choice.setAttribute("role", "group");
  choice.setAttribute("aria-label", "Which words to show");
  const to = press("Go to the change", () => shown.querySelector("mark,del").scrollIntoView({ block: "center", inline: "center" }));
  says.redraw = () => {
    const now = only || how;
    for (const b of choice.querySelectorAll("[data-how]")) b.setAttribute("aria-pressed", String(b.dataset.how === now));
    const side = (title, words) => {
      const one = make("div");
      one.append(make("h4", title), ...words);
      return one;
    };
    const body = make("div", "", now === "both" ? "both" : "");
    if (now === "both") body.append(side(HOW.before, two.before()), side(HOW.now, two.now()));
    else body.append(...two[now]());
    shown.replaceChildren(...two.notes(now), body);
    settle();
  };
  for (const [key, title] of Object.entries(HOW)) {
    const button = press(title, () => {
      how = key;
      only = "";
      for (const one of detail.querySelectorAll(".says")) one.redraw?.();
      nth = -1;
      highlight();
      unmark();
    });
    button.dataset.how = key;
    choice.append(button);
  }
  choice.append(to);
  says.look = () => (to.hidden = !out(shown.querySelector("mark,del")));
  says.append(choice, shown);
  says.redraw();
}

// Once the page has taken in a change of what is open or shown: which changes are out of view, and
// where the reader is
let settling = 0;
function settle() {
  settling ||= requestAnimationFrame(() => {
    settling = 0;
    for (const says of detail.querySelectorAll(".part[open] .says")) says.look?.();
    keepPlace();
  });
}

// Whether something is out of view: farther down, or along a wide table
function out(node) {
  if (!node?.checkVisibility()) return false;
  const box = node.getBoundingClientRect(), table = node.closest("pre.table")?.getBoundingClientRect();
  const end = wide.matches ? detail.getBoundingClientRect().bottom : innerHeight;
  return box.top > end - 20 || Boolean(table && (box.left > table.right - 20 || box.right < table.left + 20));
}

function drawDetail() {
  const s = picked;
  if (!s) {
    detail.replaceChildren();
    return;
  }
  const back = make("a", "All skills");
  back.id = "back";
  back.href = "#all";
  back.prepend(icon("M8 2L4 6l4 4"));
  back.addEventListener("click", (event) => {
    event.preventDefault();
    leave();
  });
  const title = make("h2");
  title.append(make("bdi", s.name));
  const from = make("p", "", "small");
  from.append(make("bdi", s.source), `. ${s.credit}`);

  // Whose its parts are, and a way to only those
  const whose = make("div", "", "split");
  whose.setAttribute("role", "group");
  whose.setAttribute("aria-label", "Show only");
  for (const [key, words] of Object.entries(WHOSE)) {
    const n = s.parts.filter((p) => p.whose === key).length;
    if (!n) continue;
    const button = press(`${words} `, () => narrow(kind === key ? "" : key), "press whose");
    button.dataset.whose = key;
    button.append(make("b", num(n)));
    button.setAttribute("aria-pressed", String(kind === key));
    whose.append(button);
  }

  const parts = partsOf(s), noun = sought ? "match" : "change";
  const tools = make("div", "", "tools");
  const steps = sought ? found(s).length : s.group === "changed" && parts.some((p) => p.whose !== "upstream");
  if (steps) tools.append(press(`Next ${noun}`, () => step(1)), press("Previous", () => step(-1)));
  if (parts.length > 1) {
    const all = press("", () => {
      const nodes = [...detail.querySelectorAll(".part")], open = nodes.some((node) => !node.open);
      for (const node of nodes) {
        if (open) fill(node);
        node.open = open;
      }
    });
    all.id = "every";
    tools.append(all);
  }

  const sections = make("div"), files = make("div");
  const nodes = parts.map(part);
  for (const node of nodes) (node.its.file ? files : sections).append(node);
  detail.replaceChildren(back, title, from, whose, ...(s.keep + s.put + s.took ? bar(s) : []), tools);
  if (sections.children.length) detail.append(make("h3", "In SKILL.md"), sections);
  if (files.children.length) detail.append(make("h3", "Other files"), files);
  if (!s.parts.length) detail.append(make("p", "It has no text.", "note"));
  const hidden = s.parts.length - parts.length;
  if (hidden) {
    const rest = make("p", `${many(hidden, "other part")} hidden by the search or filter. `, "note rest");
    rest.append(press(`Show all ${num(s.parts.length)}`, clear));
    detail.append(rest);
  }
  const keys = make("p", "", "small");
  keys.id = "keys";
  for (const [key, does] of [["/", "search"], ["j", "next skill"], ["k", "skill before"], ["n", `next ${noun}`],
    ["p", `${noun} before`], ["o", "open all"]]) {
    const one = make("span");
    one.append(make("kbd", key), ` ${does}`);
    keys.append(one, " ");
  }
  detail.append(keys);

  // What is open: what was before, or else the part that says most of what was asked for
  if (sought || kind || !s.open) {
    const first = (sought && nodes.find((node) => hit(node.its.text))) || nodes.find((node) => node.its.whose === "changed") || nodes[0];
    if (!sought && !kind) s.open = new Set(first ? [first.its] : []);
    if (first) open(first);
  } else for (const node of nodes) if (s.open.has(node.its)) open(node);
  nameAll();
  highlight();
}
function open(node) {
  fill(node);
  node.open = true;
}
function nameAll() {
  const button = $("every");
  if (button) button.textContent = detail.querySelector(".part:not([open])") ? "Open all" : "Close all";
}

// From one change to the next, or one match to the next, round to the first after the last. It goes
// on from where the reader is: the part with the focus, or else the one gone to last.
let at = null; // that part
let nth = -1; // and that match
function step(way) {
  const all = [...detail.querySelectorAll(".part")];
  if (sought) {
    const some = all.filter((node) => holds(node.its));
    if (!some.length) return;
    some.forEach(open);
    const matches = highlight().filter((one) => !one.startContainer.parentElement.closest(".bit"));
    // a part with no match to go to, as one found by its old name, is gone to itself
    const stops = some.flatMap((node) => {
      const its = matches.filter((one) => node.contains(one.startContainer));
      return its.length ? its.map((one) => [node, one]) : [[node, null]];
    });
    nth = nth < 0 && way < 0 ? stops.length - 1 : (nth + way + stops.length) % stops.length;
    const [node, match] = stops[nth];
    node.querySelector("summary").focus({ preventScroll: true });
    unmark();
    if (!match) node.scrollIntoView({ block: "start" });
    else {
      const here = new Highlight(match);
      here.priority = 1; // over the color of every match
      globalThis.CSS?.highlights?.set("here", here);
      center(match);
    }
    return;
  }
  const changes = all.filter((node) => node.dataset.whose !== "upstream");
  if (!changes.length) return;
  const here = document.activeElement.closest(".part") ?? (at?.isConnected ? at : detail.querySelector(".part[open]"));
  const place = all.indexOf(here);
  const next = way > 0 ? changes.find((node) => all.indexOf(node) > place) ?? changes[0]
    : changes.findLast((node) => all.indexOf(node) < place) ?? changes.at(-1);
  at = next;
  open(next);
  next.querySelector("summary").focus({ preventScroll: true });
  next.scrollIntoView({ block: "start" });
}

// Brings some words to the middle: a paragraph can be taller than the screen, so it won't do
function center(range) {
  const box = range.getBoundingClientRect(), table = range.startContainer.parentElement.closest("pre.table");
  const [pane, top, high] = wide.matches ? [detail, detail.getBoundingClientRect().top, detail.clientHeight]
    : [globalThis, 0, innerHeight];
  pane.scrollBy(0, box.top - top - high / 2);
  if (table) table.scrollLeft += box.left - table.getBoundingClientRect().left - table.clientWidth / 2;
}

// Every match in what can be read, colored without a change to what is there
function highlight() {
  if (!globalThis.CSS?.highlights) return [];
  const ranges = [];
  for (const node of sought ? detail.querySelectorAll(".name, .part[open] .words") : []) ranges.push(...matchesIn(node));
  CSS.highlights.set("found", new Highlight(...ranges));
  return ranges;
}
function unmark() {
  globalThis.CSS?.highlights?.delete("here");
}
function matchesIn(node) {
  const pieces = [], walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  for (let from = 0; walker.nextNode(); from += walker.currentNode.length) pieces.push([from, walker.currentNode]);
  let i = 0;
  // Between two pieces, a match starts in the later one and ends in the earlier one
  const place = (where, starts) => {
    while (pieces[i + 1] && (pieces[i + 1][0] < where || (starts && pieces[i + 1][0] === where))) i++;
    return [pieces[i][1], where - pieces[i][0]];
  };
  return [...node.textContent.matchAll(sought)].map((match) => {
    const range = new Range();
    range.setStart(...place(match.index, true));
    range.setEnd(...place(match.index + match[0].length, false));
    return range;
  });
}

// What is asked for

const kinds = ["", ...Object.keys(WHOSE)].map((whose) => {
  const button = press(`${whose ? WHOSE[whose] : "All parts"} `, () => narrow(whose));
  button.dataset.kind = whose;
  button.append(make("small"));
  return button;
});
$("kinds").append(...kinds);

function narrow(whose = kind) {
  const had = document.activeElement?.closest?.(".split, .rest") ? whose || kind : null; // where the focus was
  kind = whose;
  const words = field.value.trim();
  sought = words ? new RegExp(words.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&").replace(/\s+/g, "\\s+"), "giu") : null;
  // As the list would show them
  const every = skills.flatMap((s) => s.parts.filter((p) => !sought || named(s) || holds(p)));
  for (const button of kinds) {
    const its = button.dataset.kind;
    button.lastChild.textContent = num(every.filter((p) => !its || p.whose === its).length);
    button.setAttribute("aria-pressed", String(its === kind));
  }
  const shown = drawList();
  const parts = shown.reduce((n, s) => n + partsOf(s).length, 0);
  $("found").textContent = sought ? `${many(parts, "part")} in ${many(shown.length, "skill")} for “${words}”` : "";
  const to = shown.includes(picked) || page.classList.contains("reading") ? picked : wide.matches ? shown[0] ?? null : picked;
  pick(to, Boolean(picked || location.hash) && to !== picked);
  if (had !== null) (detail.querySelector(`.split [data-whose="${had}"]`) ?? detail).focus({ preventScroll: true });
}
function clear() {
  field.value = "";
  narrow("");
}

// The one way to show a skill. The page's address names it, so a reload comes back to it.
function pick(s, address = true) {
  picked = s;
  spot = held = null;
  at = null;
  nth = -1;
  unmark();
  current();
  drawDetail();
  detail.scrollTop = 0;
  if (s && address && wide.matches) history.replaceState(null, "", s.address);
}

// On a small screen one of the two shows at a time, and the browser's own way back works too
let down = 0; // how far down the list was
let came = false; // whether the list is one step back
let seeking = false; // whether the search is what the list is gone back to for
function read(push) {
  if (!page.classList.contains("reading")) down = scrollY;
  if (push) {
    history.scrollRestoration = "manual"; // or the browser moves the list after `arrive` has
    history.replaceState(null, "", "#all"); // so that a step back is to the list
    history.pushState(null, "", picked.address);
    came = true;
  }
  page.classList.add("reading");
  spot = null;
  scrollTo(0, 0);
  $("back").focus({ preventScroll: true });
}
function leave() {
  if (came) {
    history.back(); // and `arrive` does the rest
    return;
  }
  history.replaceState(null, "", "#all");
  arrive();
}
function arrive() {
  const s = skills.find((one) => one.address === location.hash);
  if (s && s !== picked) pick(s, false);
  if (s && !wide.matches) {
    read(false);
    return;
  }
  const was = page.classList.contains("reading");
  page.classList.remove("reading");
  came = false;
  if (!was) return;
  scrollTo(0, down);
  if (seeking) field.focus();
  else if (picked?.row) {
    picked.row.focus({ preventScroll: true });
    picked.row.scrollIntoView({ block: "nearest" }); // a filter may have moved it since
  }
  seeking = false;
}
addEventListener("popstate", arrive);
addEventListener("hashchange", arrive);

function along(way) {
  const rows = [...document.querySelectorAll(".row")];
  const next = rows[Math.max(0, Math.min(rows.length - 1, rows.indexOf(picked?.row) + way))];
  const s = skills.find((one) => one.row === next);
  if (!s) return;
  if (s !== picked) pick(s);
  if (page.classList.contains("reading") && !wide.matches) {
    history.replaceState(null, "", s.address);
    scrollTo(0, 0);
    $("back").focus({ preventScroll: true });
    return;
  }
  next.focus({ preventScroll: true });
  next.scrollIntoView({ block: "nearest" });
}

const KEYS = {
  "/": () => {
    seeking = page.classList.contains("reading");
    if (seeking) leave();
    else field.focus();
  },
  j: () => along(1),
  k: () => along(-1),
  n: () => step(1),
  p: () => step(-1),
  o: () => $("every")?.click(),
};
document.addEventListener("keydown", (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const { key, target } = event;
  let does = target.closest("input, select") ? null : KEYS[key];
  if (target.closest(".row") && key === "ArrowDown") does = KEYS.j;
  if (target.closest(".row") && key === "ArrowUp") does = KEYS.k;
  if (target === field && key === "Escape") does = () => {
    field.value = "";
    narrow();
  };
  if (target === field && (key === "ArrowDown" || key === "Enter")) {
    does = () => (picked?.row ?? document.querySelector(".row"))?.focus();
  }
  if (!does) return;
  event.preventDefault();
  does();
});
field.addEventListener("input", () => narrow());
$("by").addEventListener("change", drawList);
$("none").querySelector("button").addEventListener("click", () => {
  clear();
  field.focus();
});

// A change of width lays the same skill out again, and the reader stays where they were in it
let laid = wide.matches; // the width it was last laid out for
let spot = null; // the part at the top and how much of it was above, or how far down it was before the first
let held = null; // what had the focus in it
function keepPlace() {
  if (laid !== wide.matches || !(laid || page.classList.contains("reading"))) return;
  const edge = laid ? detail.getBoundingClientRect().top : $("back").getBoundingClientRect().bottom;
  const node = [...detail.querySelectorAll(".part")].findLast((one) => one.getBoundingClientRect().top < edge);
  const box = node?.getBoundingClientRect();
  spot = node ? { node, above: (edge - box.top) / box.height } : { down: laid ? detail.scrollTop : scrollY };
}
function keepFocus() {
  held = detail.contains(document.activeElement) ? document.activeElement : null;
}
detail.addEventListener("scroll", keepPlace);
addEventListener("scroll", keepPlace);
addEventListener("focusin", keepFocus);
addEventListener("click", keepFocus); // one on nothing takes the focus away without a word
wide.addEventListener("change", () => {
  const had = held, { node, above, down: far = 0 } = spot ?? {};
  laid = wide.matches;
  if (laid) {
    page.classList.remove("reading");
    came = false;
  }
  const shown = drawList();
  if (!laid) return;
  if (!shown.includes(picked)) {
    narrow();
    return;
  }
  const top = detail.getBoundingClientRect().top, box = node?.getBoundingClientRect();
  detail.scrollTop = node ? detail.scrollTop + box.top - top + above * box.height : far;
  settle();
  had?.focus({ preventScroll: true });
});

// How old this copy is. Only a file's own date says it: a page from elsewhere is as old as its visit.
if (location.protocol === "file:") {
  const day = { month: "short", day: "numeric", year: "numeric" };
  $("saved").textContent = `Saved ${new Date(document.lastModified).toLocaleDateString("en-US", day)}. `;
}
$("needs").remove();
const asked = skills.find((s) => s.address === location.hash) ?? null;
picked = asked;
narrow("");
if (asked && !wide.matches) read(false);
