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
// How much of a text the other one doesn't have
function share({ blocks }) {
  let all = 0, only = 0;
  for (const [, ...runs] of blocks) {
    runs.forEach((words, i) => {
      all += words.length;
      if (i % 2) only += words.length;
    });
  }
  return all && only / all;
}

// A part's words, as nodes: for one the person edited, theirs with what they put there marked, and
// a way to what it said when it came
function wordsOf(plant, numbers) {
  const parts = numbers.map((n) => said[plant][n]);
  if (parts.length > 1) return parts.flatMap((p) => [make("h3", p.file ?? p.what), ...spelled(p)]);
  const [p] = parts;
  if (!p.before) return spelled(p);
  const kind = p.file === undefined ? "heading" : "name";
  if (!p.says.cut && !p.before.cut && plainly(p.says) === plainly(p.before)) {
    const only = JSON.stringify(p.says.blocks) === JSON.stringify(p.before.blocks) ? `its ${kind}` : "its spacing";
    return [make("p", p.was ? `You changed only its ${kind}. It was “${p.was}”.` : `You changed only ${only}.`, "note"), ...text(p.says, p)];
  }
  const now = make("div"), before = make("div");
  const yours = share(p.says), gone = share(p.before);
  const rewritten = yours > MOST; // marking all of it would only make it hard to read
  if (!rewritten && (gone || p.before.more)) {
    const also = yours ? "also " : p.says.cut ? "" : "only ";
    const past = "farther down than this page shows";
    const where = !gone ? `, ${past}.`
      : `. They're marked under “As it came”${p.before.more ? `, apart from some ${past}` : ""}.`;
    now.append(make("p", `You ${also}took words out${where}`, "note"));
  }
  if (p.was) now.append(make("p", `Its ${kind} was “${p.was}”.`, "note"));
  if (rewritten) now.append(make("p", "You wrote nearly all of this anew.", "note"));
  now.append(...text(p.says, p, rewritten ? "" : "mark"));
  if (!rewritten && !gone && !p.before.more) before.append(make("p", "You took no words out.", "note"));
  before.append(...text(p.before, null, rewritten ? "" : "del"));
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

// A text's blocks, as nodes, with what only it has in elements named `apart`. `p` is the part the
// text stands in today; what a part said when it came stands in none.
function text({ blocks, cut }, p, apart = "") {
  if (!blocks.length) return [make("p", "It has no words of its own.", "note")];
  const nodes = blocks.map(([kind, ...runs]) => {
    const block = make(kind === "code" || kind === "table" ? "pre" : "p", "", `words ${kind}`);
    if (kind === "table") {
      block.tabIndex = 0; // it scrolls sideways
      block.setAttribute("role", "region");
      block.setAttribute("aria-label", "Table");
    }
    const looks = kind === "prose" ? looksOf(runs.join("")) : null;
    let from = 0;
    runs.forEach((words, i) => {
      const into = apart && i % 2 ? block.appendChild(make(apart)) : block;
      into.append(...(looks ? styled(words, looks.subarray(from, from + words.length)) : [words]));
      from += words.length;
    });
    return block;
  });
  if (cut) {
    const rest = p ? `it. The rest is in ${p.file ?? "SKILL.md"}, in the skill's folder.` : "the original.";
    nodes.push(make("p", `This is only the start of ${rest}`, "note"));
  }
  return nodes;
}

// Markdown keeps every character, and shows what each does: how one looks is a sum of these
const BOLD = 1, ITALIC = 2, CODE = 4, FAINT = 8;
const LOOKS = [[BOLD, "bold"], [ITALIC, "italic"], [CODE, "code"], [FAINT, "faint"]];
const STARTS = /^(\s*)(#{1,6}(?=\s)|[-*+](?=\s)|\d+[.)](?=\s)|>+|(?:[-*_]\s*){3,}$)/;
const INLINE = /\\[!-/:-@[-`{-~]|`+|\*+|_+|!?\[(?=[^[\]]*\]\([^()]*\))|\]\([^()]*\)/g;
const LETTER = /[\p{L}\p{N}]/u;

function looksOf(words) {
  const looks = new Uint8Array(words.length);
  let at = 0;
  const add = (look, from, to) => {
    for (let i = at + from; i < at + to; i++) looks[i] |= look;
  };
  for (const line of words.split("\n")) {
    const start = STARTS.exec(line);
    if (start) {
      add(FAINT, start[1].length, start[0].length);
      if (start[2][0] === "#") add(BOLD, start[0].length, line.length);
    }
    inline(line, start ? start[0].length : 0, add);
    at += line.length + 1;
  }
  return looks;
}

// Each kind of mark is open at most once at a time, so a line is read once whatever is in it
function inline(line, from, add) {
  const ticks = new Map(); // where each length of backticks is met last
  for (const run of line.matchAll(/`+/g)) ticks.set(run[0].length, run.index);
  const open = [];
  INLINE.lastIndex = from;
  for (let found; (found = INLINE.exec(line)); ) {
    const [mark] = found, start = found.index, end = start + mark.length;
    if (mark[0] === "`") {
      if (!(ticks.get(mark.length) > start)) continue;
      const close = new RegExp(`(?<!\`)${mark}(?!\`)`, "g");
      close.lastIndex = end;
      const stop = close.exec(line).index;
      add(FAINT, start, end);
      add(CODE, end, stop);
      add(FAINT, stop, stop + mark.length);
      INLINE.lastIndex = stop + mark.length;
    } else if (mark.endsWith("[") || mark[0] === "]") {
      add(FAINT, start, end); // the edges of a link, its address among them
    } else if (mark[0] !== "\\" && mark.length < 4) {
      const before = line[start - 1] ?? " ", after = line[end] ?? " ";
      const inWord = mark[0] === "_"; // where it is a letter like the others
      const at = open.findLastIndex((one) => one.mark === mark);
      if (at >= 0 && /\S/.test(before) && !(inWord && LETTER.test(after))) {
        add((mark.length > 1 ? BOLD : 0) | (mark.length % 2 ? ITALIC : 0), open[at].end, start);
        add(FAINT, open[at].start, open[at].end);
        add(FAINT, start, end);
        open.length = at;
      } else if (/\S/.test(after) && !(inWord && LETTER.test(before))) {
        if (at >= 0) open.splice(at, 1);
        open.push({ mark, start, end });
      }
    }
  }
}

function styled(words, looks) {
  const nodes = [];
  for (let from = 0, to; from < words.length; from = to) {
    for (to = from + 1; to < words.length && looks[to] === looks[from]; ) to++;
    const piece = words.slice(from, to), look = looks[from];
    nodes.push(look ? make("span", piece, LOOKS.filter(([bit]) => look & bit).map(([, name]) => name).join(" ")) : piece);
  }
  return nodes;
}
