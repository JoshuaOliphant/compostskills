const $ = (id) => document.getElementById(id);
function make(tag, words = "", kind = "") {
  const node = document.createElement(tag);
  node.textContent = words;
  if (kind) node.className = kind;
  return node;
}

// What every part says, plant by plant, in the order it is read
const said = JSON.parse($("words").textContent);

const MOST = 0.8;
// The words alone, to tell an edit from a change of spacing
const plainly = ({ blocks }) => blocks.map(([, ...runs]) => runs.join("")).join(" ").replace(/\s+/g, " ").trim();
function shareOfYours({ blocks }) {
  let all = 0, yours = 0;
  for (const [, ...runs] of blocks) {
    runs.forEach((words, i) => {
      all += words.length;
      if (i % 2) yours += words.length;
    });
  }
  return all && yours / all;
}

// A part's words, as nodes: for one the person edited, theirs with what they put there marked, and
// a way to what it said when it came
function wordsOf(plant, numbers) {
  const parts = numbers.map((n) => said[plant][n]);
  if (parts.length > 1) return parts.flatMap((p) => [make("h3", p.file ?? p.what), ...spelled(p)]);
  const [p] = parts;
  if (!p.before) return spelled(p);
  const kind = p.file === undefined ? "heading" : "name";
  if (plainly(p.says) === plainly(p.before)) {
    const only = JSON.stringify(p.says.blocks) === JSON.stringify(p.before.blocks) ? `its ${kind}` : "its spacing";
    return [make("p", p.was ? `You changed only its ${kind}. It was “${p.was}”.` : `You changed only ${only}.`, "note"), ...text(p.says, p)];
  }
  const now = make("div"), before = make("div");
  const yours = shareOfYours(p.says);
  const rewritten = yours > MOST; // marking all of it would only make it hard to read
  if (!yours && !p.says.cut) now.append(make("p", "You only took words out. They're under “As it came”.", "note"));
  if (p.was) now.append(make("p", `Its ${kind} was “${p.was}”.`, "note"));
  if (rewritten) now.append(make("p", "You wrote nearly all of this anew.", "note"));
  now.append(...text(p.says, p, !rewritten));
  before.append(...text(p.before, p));
  before.hidden = true;
  const choice = make("div", "", "choice");
  choice.setAttribute("role", "group");
  choice.setAttribute("aria-label", "Which words to show");
  const buttons = [["Your version", now], ["As it came", before]].map(([name, shown]) => {
    const button = make("button", name);
    button.type = "button";
    button.setAttribute("aria-pressed", String(shown === now));
    button.addEventListener("click", () => {
      now.hidden = shown !== now;
      before.hidden = shown !== before;
      for (const b of buttons) b.setAttribute("aria-pressed", String(b === button));
    });
    return button;
  });
  choice.append(...buttons);
  return [choice, now, before];
}

function spelled(p) {
  if (!p.says) return [make("p", "It isn't text, so there is nothing to read.", "note")];
  return text(p.says, p);
}

function text({ blocks, cut }, p, marked = true) {
  if (!blocks.length) return [make("p", "It has no words of its own.", "note")];
  const nodes = blocks.map(([code, ...runs]) => {
    const block = make(code ? "pre" : "p", "", "words");
    runs.forEach((words, i) => block.append(marked && i % 2 ? make("mark", words) : words));
    return block;
  });
  if (cut) nodes.push(make("p", `This is only the start of it. The rest is in ${p.file ?? "SKILL.md"}, in the skill's folder.`, "note"));
  return nodes;
}
