
"use strict";
{
const $ = (id) => document.getElementById(id);
const view = $("view");
const svg = view.querySelector("svg");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const REACH = 24; // pixels: how far from a leaflet a finger may land

// Each fern with its leaflets in the order the arrow keys take: SKILL.md's frond, then the others,
// the front one first. `home` marks its place among the others, which it leaves while it is chosen.
const ferns = [...svg.querySelectorAll(".fern")].map((node) => {
  const home = document.createComment("");
  node.before(home);
  const fronds = [...node.querySelectorAll("[data-frond]")].reverse();
  const leaflets = fronds.flatMap((frond) => [...frond.querySelectorAll(".leaflet")]);
  return { node, home, leaflets };
}).sort((a, b) => a.node.dataset.fern - b.node.dataset.fern);
const foot = (fern) => fern.node.transform.baseVal[0].matrix;
const across = [...ferns.keys()].sort((a, b) => foot(ferns[a]).e - foot(ferns[b]).e);
const names = [...document.querySelectorAll("#find button")];

let chosen = -1; // a fern
let leaf = -1; // one of its leaflets

function tell(what, where, leaflet) {
  $("what").textContent = what;
  $("where").textContent = where;
  $("whose").hidden = !leaflet;
  if (leaflet) {
    $("whose").dataset.owner = leaflet.dataset.owner;
    $("whose").lastElementChild.textContent = leaflet.dataset.whose;
  }
}

// A node that moves loses the focus, so give it back
function keepingFocus(node, move) {
  const focused = document.activeElement === node;
  move();
  if (focused) node.focus({ preventScroll: true });
}

const focusFern = (fern) => fern.node.focus({ preventScroll: true });

function choose(fern, leaflet = -1) {
  const last = ferns[chosen];
  if (last && chosen !== fern) {
    last.node.classList.remove("is", "lit");
    keepingFocus(last.node, () => last.home.after(last.node));
  }
  svg.querySelector(".leaflet.is")?.classList.remove("is");
  const moved = chosen !== fern;
  chosen = fern;
  leaf = leaflet;
  svg.classList.toggle("chosen", fern >= 0);
  for (const b of names) b.setAttribute("aria-pressed", String(+b.dataset.fern === fern));
  if (fern < 0 && $("walk").contains(document.activeElement)) focusFern(last);
  $("up").disabled = $("down").disabled = fern < 0;
  if (fern < 0) {
    tell("Pick a leaflet", $("slip").dataset.start);
    return;
  }
  const { node, leaflets } = ferns[fern];
  if (moved) {
    keepingFocus(node, () => svg.append(node));
    for (const f of ferns) f.node.tabIndex = f.node === node ? 0 : -1;
  }
  node.classList.add("is");
  node.classList.toggle("lit", leaflet >= 0);
  if (leaflet < 0) {
    tell(node.dataset.name, node.dataset.said);
  } else {
    const one = leaflets[leaflet];
    one.classList.add("is");
    tell(one.dataset.what, one.dataset.where, one);
  }
}

function walk(step) {
  const count = ferns[chosen].leaflets.length;
  if (!count) return;
  choose(chosen, leaf < 0 ? (step > 0 ? 0 : count - 1) : (leaf + step + count) % count);
}

function bring(fern) {
  const box = ferns[fern].node.getBoundingClientRect();
  const frame = view.getBoundingClientRect();
  view.scrollBy({
    left: box.left + box.width / 2 - frame.left - frame.width / 2,
    behavior: still.matches ? "auto" : "smooth",
  });
}

// The leaflet nearest a point on the screen, no farther than a finger is wide

const outlines = new Map();
function outline(leaflet) {
  if (!outlines.has(leaflet)) {
    const d = leaflet.querySelector("path").getAttribute("d");
    const at = d.match(/-?[\d.]+/g).map(Number);
    const points = [];
    for (let i = 0; i < at.length; i += 2) points.push([at[i], at[i + 1]]);
    if (d.endsWith("Z")) points.push(points[0]);
    outlines.set(leaflet, points);
  }
  return outlines.get(leaflet);
}

function away(x, y, [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay;
  const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(x - ax - t * dx, y - ay - t * dy);
}

function nearest(x, y) {
  let best = null;
  let least = REACH;
  ferns.forEach(({ node, leaflets }, fern) => {
    const box = node.getBoundingClientRect();
    if (x < box.left - REACH || x > box.right + REACH) return;
    if (y < box.top - REACH || y > box.bottom + REACH) return;
    const matrix = node.lastElementChild.getScreenCTM();
    const at = new DOMPoint(x, y).matrixTransform(matrix.inverse());
    leaflets.forEach((leaflet, i) => {
      const points = outline(leaflet);
      for (let k = 1; k < points.length; k++) {
        const far = away(at.x, at.y, points[k - 1], points[k]) * matrix.a;
        if (far <= least) {
          least = far;
          best = [fern, i];
        }
      }
    });
  });
  return best;
}

svg.addEventListener("click", (event) => {
  const node = event.target.closest(".fern");
  const fern = node ? +node.dataset.fern : -1;
  if (event.detail === 0 && node) return choose(fern); // a screen reader pressed the fern itself
  const leaflet = event.target.closest(".leaflet");
  if (leaflet) return choose(fern, ferns[fern].leaflets.indexOf(leaflet));
  choose(...(nearest(event.clientX, event.clientY) ?? [-1]));
});

view.addEventListener("keydown", (event) => {
  const node = event.target.closest(".fern");
  if (!node || event.altKey || event.ctrlKey || event.metaKey) return;
  const fern = +node.dataset.fern;
  const side = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  const along = { ArrowDown: -1, ArrowUp: 1 }[event.key];
  if (side) {
    const next = across[across.indexOf(fern) + side];
    if (next !== undefined) {
      quietly(() => choose(next)); // the focus moving there says its name
      focusFern(ferns[next]);
      bring(next);
    }
  } else if (along) {
    if (chosen !== fern) choose(fern);
    walk(along);
  } else if (event.key === "Enter" || event.key === " ") {
    choose(fern);
  } else {
    return;
  }
  event.preventDefault();
});

function quietly(act) {
  $("told").setAttribute("aria-live", "off");
  act();
  requestAnimationFrame(() => $("told").setAttribute("aria-live", "polite"));
}

addEventListener("keydown", (event) => {
  if (event.key === "Escape" && chosen >= 0) choose(-1);
});
$("up").addEventListener("click", () => walk(1));
$("down").addEventListener("click", () => walk(-1));
for (const button of names) {
  button.addEventListener("click", () => {
    choose(+button.dataset.fern);
    scrollTo({ top: 0, behavior: still.matches ? "auto" : "smooth" });
    bring(+button.dataset.fern);
  });
}

// Wake the page: until here it is a picture, with nothing on it that asks to be pressed

document.documentElement.classList.add("awake");
$("walk").hidden = $("find").hidden = false;
$("told").setAttribute("aria-live", "polite");
svg.setAttribute("aria-label", "Your ferns. Left and right go from fern to fern, up and down along a fern's leaflets.");
const middle = [...across].sort((a, b) => Math.abs(foot(ferns[a]).e) - Math.abs(foot(ferns[b]).e))[0];
ferns.forEach(({ node }, i) => {
  node.setAttribute("role", "button");
  node.tabIndex = i === middle ? 0 : -1;
});
choose(-1);

// Start in the middle of the gully, or of the ferns when there are only a few

const boxes = ferns.map((f) => f.node.getBoundingClientRect());
const left = Math.min(...boxes.map((box) => box.left));
const right = Math.max(...boxes.map((box) => box.right));
const few = right - left < 1.5 * view.clientWidth;
const center = few ? (left + right) / 2 - view.getBoundingClientRect().left : view.scrollWidth / 2;
view.scrollLeft = center - view.clientWidth / 2;
}
