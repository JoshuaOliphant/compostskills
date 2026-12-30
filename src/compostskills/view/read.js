const $ = (id) => document.getElementById(id);
function make(tag, words = "", kind = "") {
  const node = document.createElement(tag);
  node.textContent = words;
  if (kind) node.className = kind;
  return node;
}

const MOST = 0.8; // of a part: with more of it theirs, marking it all would only make it hard to read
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

// What to show of a part the person edited: its two versions, with what only one has marked, and what
// is said of them. `alone` when the words are the same, so there is only one to read.
function edited(p) {
  const kind = p.file ? "name" : "heading";
  if (!p.says.cut && !p.before.cut && plainly(p.says) === plainly(p.before)) {
    const only = JSON.stringify(p.says.blocks) === JSON.stringify(p.before.blocks) ? `its ${kind}` : "its spacing";
    const note = p.was ? `You changed only its ${kind}. It was “${p.was}”.` : `You changed only ${only}.`;
    return { alone: true, notes: () => [make("p", note, "note")], now: () => text(p.says, p) };
  }
  const yours = share(p.says), gone = share(p.before), anew = yours > MOST;
  const past = "farther down than this page shows";
  // `how` is the version asked for: "now", "before" or "both"
  function notes(how) {
    const said = [];
    if (p.was) said.push(`Its ${kind} was “${p.was}”.`);
    if (anew) said.push("You wrote nearly all of this anew, so the words aren't marked.");
    else if (how === "before" && !gone && !p.before.more) said.push("You took no words out.");
    else if (how === "now" && gone) {
      const also = yours ? "also " : p.says.cut ? "" : "only ";
      const some = p.before.more ? `, apart from some ${past}` : "";
      said.push(`You ${also}took words out. They're marked under “As it came”${some}.`);
    } else if (p.before.more) said.push(`You took ${gone ? "more " : ""}words out ${past}.`);
    return said.map((words) => make("p", words, "note"));
  }
  return {
    notes,
    now: () => text(p.says, p, anew ? "" : "mark"),
    before: () => text(p.before, null, anew ? "" : "del"),
  };
}

function spelled(p) {
  return p.says ? text(p.says, p) : [make("p", "It isn't text, so there is nothing to read.", "note")];
}

// A text's blocks, as nodes, with what only it has in elements named `apart`. `p` is the part the
// text stands in; what a part said when it came stands in none.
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
    const rest = !p || p.whose === "gone" ? "the original."
      : `it. The rest is in ${p.file ? p.what : "SKILL.md"}, in the skill's folder.`;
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
