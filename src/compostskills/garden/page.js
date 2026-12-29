const beds = $("beds");
const slip = $("slip");
const key = $("key");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const REACH = 24; // pixels: how far from a part a finger may land

// Each plant with its parts in the order the arrow keys take: up SKILL.md's stem, then up the
// others, the nearest first.
const plants = [...beds.querySelectorAll(".plant")].map((node) => ({
  node,
  svg: node.querySelector("svg"),
  parts: [...node.querySelectorAll("[data-stem]")].reverse()
    .flatMap((stem) => [...stem.querySelectorAll(".part")]),
}));
const numberOf = (node) => plants.findIndex((p) => p.node === node);
const vegetableOf = (node) => node.closest(".bed").dataset.vegetable;

let chosen = -1; // a plant
let at = -1; // one of its parts
let tall = 0; // how high the slip is while it tells of a part

function choose(plant, part = -1) {
  beds.querySelectorAll(".is").forEach((node) => node.classList.remove("is", "lit"));
  const last = plants[chosen];
  chosen = plant;
  at = part;
  const now = plants[plant];
  beds.classList.toggle("chosen", Boolean(now));
  const held = slip.contains(document.activeElement);
  $("told").hidden = $("leave").hidden = $("walk").hidden = !now;
  $("again").hidden = true;
  key.hidden = Boolean(now);
  if (!now) {
    slip.classList.remove("telling");
    if (last && held) last.svg.focus({ preventScroll: true });
    return;
  }
  now.node.classList.add("is");
  for (const p of plants) p.svg.tabIndex = p === now ? 0 : -1;
  slip.classList.add("telling");
  tall = slip.offsetHeight;
  const one = now.parts[part];
  if (one && one.dataset.owner !== beds.dataset.only) only(null);
  slip.classList.toggle("telling", Boolean(one));
  $("whose").hidden = !one;
  if (one) {
    now.node.classList.add("lit");
    one.classList.add("is");
    const like = `.${vegetableOf(now.node)}[data-mark="${one.dataset.owner}"]`;
    $("whose").querySelector("svg")?.remove();
    $("whose").prepend(key.querySelector(like).cloneNode(true));
    $("whose").lastElementChild.textContent = one.dataset.whose;
  }
  $("what").textContent = one ? one.dataset.what : now.node.dataset.name;
  $("where").textContent = one ? one.dataset.where : now.node.dataset.said;
  $("says").replaceChildren(...(one ? wordsOf(plant, one.dataset.parts.split(" ")) : []));
  $("says").hidden = !one || (one.dataset.owner !== "gone" && $("says").children.length < 2 && !$("says").querySelector(".words")); // it's said above
  $("told").scrollTop = 0;
  tally();
  overflow();
}

// What the slip says can be longer than its box: then the keyboard can reach it, to scroll it, and
// its lower edge fades until its end is reached
function overflow() {
  const told = $("told");
  if (told.scrollHeight > told.clientHeight + 1) told.tabIndex = 0;
  else told.tabIndex = -1;
  slip.classList.toggle("more", goesOn());
  const to = nextChange();
  if (to) $("to-change").textContent = `Change ${to.way}`;
  else if (document.activeElement === $("to-change")) told.focus({ preventScroll: true });
  $("to-change").hidden = !to;
}
const goesOn = () => $("told").scrollTop + $("told").clientHeight < $("told").scrollHeight - 1;

// Which way some words are from a view, or "" when their start can be read there: a wide table shows
// only some of its columns
const tableOf = (words) => (words.startContainer?.parentElement ?? words).closest(".table");
function wayTo(words, { top, bottom }) {
  const start = words.getBoundingClientRect(), table = tableOf(words)?.getBoundingClientRect();
  if (start.top >= bottom) return "below";
  if (start.top < top - 1) return "above";
  if (table && start.left >= table.right) return "to the right";
  return table && start.left < table.left - 1 ? "to the left" : "";
}
function aside(words) {
  const table = tableOf(words);
  if (table) table.scrollLeft += words.getBoundingClientRect().left - table.getBoundingClientRect().left - table.clientWidth / 3;
}

// The change to go to: the next after the one last gone to or, once that is out of view, after those
// in view. Past the last, the first
let reached = null;
function nextChange() {
  const { top, bottom } = $("told").getBoundingClientRect();
  const view = { top, bottom: bottom - (goesOn() ? 24 : 0) }; // less what is faded
  const marks = [...$("says").querySelectorAll("mark,del")].filter((mark) => mark.checkVisibility())
    .map((mark) => ({ mark, way: wayTo(mark, view) }));
  const from = marks.findIndex(({ mark, way }) => mark === reached && !way);
  const last = from >= 0 ? from : marks.findLastIndex(({ way }) => !way);
  const after = marks.slice(last + 1).find(({ way }) => (last >= 0 ? way : way === "below"));
  return after ?? marks.find(({ way }) => way);
}
$("to-change").addEventListener("click", () => {
  const { mark } = nextChange(), told = $("told"), box = told.getBoundingClientRect();
  reached = mark;
  aside(mark);
  told.scrollBy({ top: mark.getBoundingClientRect().top - box.top - box.height / 3, behavior: still.matches ? "auto" : "smooth" });
});
$("says").addEventListener("click", overflow); // "Your version" and "As it came"
$("says").addEventListener("scroll", overflow, { passive: true, capture: true }); // a table's own
$("told").addEventListener("scroll", overflow, { passive: true });
const sized = new ResizeObserver(() => {
  overflow();
  document.documentElement.style.scrollPaddingBottom = `${slip.offsetHeight}px`; // what has focus stays above it
});
for (const node of [slip, $("told"), $("says")]) sized.observe(node);

// The parts that can be gone through: a plant's or, with a kind lit, all of that kind in the garden
function stopsNow() {
  const lit = beds.dataset.only;
  return plants.flatMap(({ parts }, plant) => parts.map((part, i) => ({ plant, i, part })))
    .filter(({ plant, part }) => (lit ? part.dataset.owner === lit : plant === chosen));
}

// Which of them is chosen, and how many there are
function tally() {
  const stops = stopsNow(), nth = stops.findIndex((s) => s.plant === chosen && s.i === at) + 1;
  $("count").textContent = nth ? `${nth} of ${stops.length}` : `${stops.length} in all`;
}

// Go to the next of them, or the one before
function walk(step) {
  const stops = stopsNow(), count = stops.length;
  if (!count) return;
  let next;
  if (at >= 0) next = (stops.findIndex((s) => s.plant === chosen && s.i === at) + step + count) % count;
  else if (step > 0) next = Math.max(stops.findIndex((s) => s.plant >= chosen), 0);
  else next = (stops.findLastIndex((s) => s.plant <= chosen) + count) % count;
  const { plant, i } = stops[next];
  const along = beds.contains(document.activeElement);
  choose(plant, i);
  if (along) plants[plant].svg.focus({ preventScroll: true });
  bring();
}

// How much of the view's top the bar takes
const ceiling = () => parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;

// Bring what is chosen into view above the slip: the plant's foot and name with as much of it as
// fits, or else the chosen part in the middle, so that the next ones are in view too
function bring() {
  const { node, parts } = plants[chosen];
  const box = node.getBoundingClientRect();
  const top = ceiling(), fits = box.height < innerHeight - tall - top - 8;
  const room = innerHeight - (fits ? tall : slip.offsetHeight); // reading its parts will move nothing
  const seen = (r) => r.top >= top + 4 && r.bottom <= room - 4;
  const part = parts[at]?.getBoundingClientRect();
  if (seen(fits || !part ? box : part)) return;
  let by = box.height < room - top - 8 ? (box.top + box.bottom - room - top) / 2 : box.bottom - room + 12;
  if (part && part.top - by < top + 12) by = (part.top + part.bottom - room - top) / 2;
  scrollBy({ top: by, behavior: still.matches ? "auto" : "smooth" });
}

function go(plant, part) {
  if (part === undefined) quietly(() => choose(plant)); // the focus moving there says its name
  else choose(plant, part);
  plants[plant].svg.focus({ preventScroll: true });
  bring();
}

function quietly(act) {
  const spoken = [$("about"), $("count")];
  for (const node of spoken) node.setAttribute("aria-live", "off");
  act();
  requestAnimationFrame(() => spoken.forEach((node) => node.setAttribute("aria-live", "polite")));
}

// The part nearest a point on the screen, no farther than a finger is wide

const outlines = new Map(); // of each part, points along everything drawn for it, in its plant's units
function outline(part) {
  if (!outlines.has(part)) {
    const toPlant = part.ownerSVGElement.getScreenCTM().inverse();
    outlines.set(part, [...part.querySelectorAll("path,circle,ellipse")].map((shape) => {
      const matrix = toPlant.multiply(shape.getScreenCTM());
      const long = shape.getTotalLength();
      const steps = Math.max(2, Math.min(24, Math.ceil(long / 4)));
      return Array.from({ length: steps + 1 }, (_, i) =>
        shape.getPointAtLength((long * i) / steps).matrixTransform(matrix));
    }));
  }
  return outlines.get(part);
}

function away(p, a, b) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
}

function nearest(x, y) {
  let best = null;
  let least = REACH;
  plants.forEach(({ svg, parts }, plant) => {
    const box = svg.getBoundingClientRect();
    if (x < box.left - REACH || x > box.right + REACH) return;
    if (y < box.top - REACH || y > box.bottom + REACH) return;
    const matrix = svg.getScreenCTM();
    const point = new DOMPoint(x, y).matrixTransform(matrix.inverse());
    parts.forEach((part, i) => {
      for (const points of outline(part)) {
        for (let k = 1; k < points.length; k++) {
          const far = away(point, points[k - 1], points[k]) * matrix.a;
          if (far <= least) {
            least = far;
            best = [plant, i];
          }
        }
      }
    });
  });
  return best;
}

// What a press on `target` at a point chooses: a plant by its name, or a part
function meant(target, x, y) {
  const plant = numberOf(target.closest(".plant"));
  if (target.closest(".tag")) return [plant];
  const part = target.closest(".part");
  return part ? [plant, plants[plant].parts.indexOf(part)] : nearest(x, y) ?? [-1];
}

beds.addEventListener("click", (event) => {
  const read = event.detail === 0; // a screen reader pressing the plant itself
  choose(...(read ? [numberOf(event.target.closest(".plant"))] : meant(event.target, event.clientX, event.clientY)));
  if (chosen < 0) return;
  plants[chosen].svg.focus({ preventScroll: true }); // so the arrow keys go on from here
  bring();
});

// A mouse resting on the garden is shown the part that a click would choose, with a rim around it

let mouse = null;
let rim = null;
function point() {
  const target = mouse && document.elementFromPoint(...mouse);
  const [plant, i] = target?.closest("#beds") ? meant(target, ...mouse) : [-1];
  const part = plants[plant]?.parts[i];
  if (rim?.nextSibling === (part ?? null) && part) return;
  rim?.remove();
  rim = null;
  if (!part) return;
  rim = part.cloneNode(true);
  rim.querySelector("title").remove();
  for (const { name } of [...rim.attributes]) if (name !== "transform") rim.removeAttribute(name);
  rim.classList.add("rim");
  part.before(rim);
}
document.addEventListener("pointermove", (event) => {
  mouse = event.pointerType === "mouse" ? [event.clientX, event.clientY] : null;
  point();
});
document.documentElement.addEventListener("pointerleave", () => {
  mouse = null;
  point();
});
addEventListener("scroll", point, { passive: true });

document.addEventListener("click", (event) => {
  if (!event.target.closest("#find")) $("find").open = false;
  if (chosen >= 0 && !event.target.closest("#beds,#slip,#bar,a,summary")) choose(-1);
});

beds.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  const plant = numberOf(event.target.closest(".plant"));
  if (plant < 0) return;
  const side = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  const along = { ArrowDown: -1, ArrowUp: 1 }[event.key];
  if (side) {
    if (plants[plant + side]) go(plant + side);
  } else if (along) {
    if (chosen !== plant) choose(plant);
    walk(along);
  } else if (event.key === "Enter" || event.key === " ") {
    choose(plant);
    bring();
  } else {
    return;
  }
  event.preventDefault();
});

// The key: pressing a mark lights only the parts of that kind

const kinds = [...key.querySelectorAll(".kind")].flatMap((plain) => {
  if (!beds.querySelector(`[data-owner=${plain.dataset.show}]`)) return []; // none to light
  const button = document.createElement("button");
  button.type = "button";
  button.className = "kind";
  button.dataset.show = plain.dataset.show;
  button.append(...plain.childNodes);
  const [mark, means] = button.lastElementChild.childNodes;
  button.setAttribute("aria-label", `${mark.textContent}, ${means.textContent.trim()}`);
  plain.replaceWith(button);
  button.addEventListener("click", () => {
    only(beds.dataset.only === button.dataset.show ? null : button.dataset.show);
    if (beds.dataset.only) show(beds.dataset.only);
  });
  return button;
});

function only(kind) {
  if (kind) beds.dataset.only = kind;
  else delete beds.dataset.only;
  for (const b of kinds) b.setAttribute("aria-pressed", String(b.dataset.show === kind));
  const what = kind ? key.querySelector(`[data-show=${kind}] b`).textContent.toLowerCase() : "part";
  $("previous").setAttribute("aria-label", `Previous ${what}`);
  $("following").setAttribute("aria-label", `Next ${what}`);
  tally();
}

// Scroll to the nearest part of a kind, when none is in view to light
function show(kind) {
  const top = ceiling(), room = innerHeight - slip.offsetHeight;
  let by = 0, least = Infinity;
  for (const part of beds.querySelectorAll(`[data-owner=${kind}]`)) {
    const box = part.getBoundingClientRect();
    const far = Math.max(top - box.top, box.bottom - room, 0);
    if (far < least) {
      least = far;
      by = (box.top + box.bottom - room - top) / 2;
    }
  }
  if (least > 0) scrollBy({ top: by, behavior: still.matches ? "auto" : "smooth" });
}

// It wears the vegetable of the bed in the middle of the view

function wear() {
  if (beds.hidden) return;
  const middle = (innerHeight - slip.offsetHeight) / 2;
  let least = Infinity;
  for (const bed of beds.children) {
    const box = bed.getBoundingClientRect();
    const far = Math.max(box.top - middle, middle - box.bottom, 0);
    if (far < least) {
      least = far;
      key.dataset.wears = bed.dataset.vegetable;
    }
  }
}
addEventListener("scroll", wear, { passive: true });

// Once the bar is held at the top it stands on a strip, so that nothing is read through it
const bar = $("bar");
function hold() {
  const { position, top } = getComputedStyle(bar);
  bar.classList.toggle("held", position === "sticky" && scrollY > 0 && bar.getBoundingClientRect().top <= parseFloat(top) + 0.5);
}
addEventListener("scroll", hold, { passive: true });
addEventListener("resize", () => {
  wear();
  hold();
  if (chosen >= 0) overflow();
});

addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || beds.hidden) return;
  if ($("find").open) {
    $("find").open = false;
    $("find").firstElementChild.focus();
    return;
  }
  choose(-1);
  only(null);
});
$("back").addEventListener("click", () => choose(-1));
$("following").addEventListener("click", () => walk(1));
$("previous").addEventListener("click", () => walk(-1));

$("find").addEventListener("focusout", (event) => {
  if (event.relatedTarget && !$("find").contains(event.relatedTarget)) $("find").open = false;
});
const plantOf = (link) => +link.hash.slice("#plant-".length);
for (const link of document.querySelectorAll("#find a")) {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    $("find").open = false; // it stands over the garden, and would hide the plant
    go(plantOf(link));
  });
}

// From the heap, the slip is about the part that was picked, not all that its cut stem stands for

let from = null; // the link that was picked
for (const link of document.querySelectorAll("#heap a")) {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    go(plantOf(link), +link.dataset.mark);
    const beside = link.closest("ul").querySelectorAll(
      `[href="${link.getAttribute("href")}"][data-mark="${link.dataset.mark}"]`).length - 1;
    if (beside) {
      $("what").textContent = link.firstElementChild.textContent;
      $("where").textContent =
        `Left out with ${beside} other${beside > 1 ? "s" : ""} beside it. They're on the compost heap.`;
      $("says").replaceChildren(...wordsOf(plantOf(link), [link.dataset.part]));
    }
    from = link;
    $("again").hidden = false;
    overflow();
    bring();
  });
}
$("again").addEventListener("click", () => {
  choose(-1);
  from.scrollIntoView({ block: "center", behavior: still.matches ? "auto" : "smooth" });
  from.focus({ preventScroll: true });
});
$("to-heap").addEventListener("click", (event) => {
  const list = $("heap").querySelector("details");
  if (!list) return;
  event.preventDefault();
  list.open = true;
  $("heap").scrollIntoView({ behavior: still.matches ? "auto" : "smooth" });
  list.querySelector("summary").focus({ preventScroll: true });
});

// The file is as old as the garden on it. One read from a web address has a date of its own.
if (location.protocol === "file:") {
  const day = { month: "short", day: "numeric", year: "numeric" };
  $("saved").textContent = `Saved ${new Date(document.lastModified).toLocaleDateString("en-US", day)}`;
  $("saved").hidden = false;
}

// Wake the page: until here it is a picture, with nothing on it that asks to be pressed

document.documentElement.classList.add("awake");
$("about").setAttribute("aria-live", "polite");
$("count").setAttribute("aria-live", "polite");
key.setAttribute("role", "group");
key.setAttribute("aria-label", "What each mark means. Press one to light only those.");
beds.setAttribute("role", "group");
beds.setAttribute("aria-label", "Your plants. Left and right go from plant to plant, up and down along a plant's parts.");
plants.forEach(({ svg }, i) => {
  svg.setAttribute("role", "button");
  svg.tabIndex = i ? -1 : 0;
});
only(null);
wear();
