// Three parts of the report: what the deck leaves out, every number in it, and what to ask the founder.
import { KINDS, el, openSlide } from "./slides.js";

const slideLink = (report, e) => el("button", { type: "button", className: "slide-ref", onclick: () => openSlide(report, e.page, [e]) }, `Slide ${e.page}`);

export function gapsSection(report) {
  const having = (status) => report.gaps.filter((g) => g.status === status);
  const covered = having("covered"), partly = having("partly"), missing = having("missing");
  const row = (g) => el("li", { className: g.status }, el("i", { className: "mini" }), el("div", {}, el("h4", {}, g.title),
    g.still_unknown && el("p", {}, g.still_unknown),
    g.evidence && el("p", { className: "from" }, el("q", {}, g.evidence.quote), " ", slideLink(report, g.evidence))));
  const group = (title, rows) => rows.length ? el("div", {}, el("h3", {}, title), el("ul", {}, rows.map(row))) : null;
  return el("section", { className: "gaps", id: "gaps" },
    el("div", { className: "gaps-head" }, el("h2", {}, missing.length ? "What it leaves out" : "What it covers"),
      el("p", {}, `Investors nearly always ask about these ${report.gaps.length} things. The deck answers ${covered.length || "none"} of them` +
        `${partly.length ? ` and touches on ${partly.length} more` : ""}.`),
      el("div", { className: "strip", "aria-hidden": "true" }, [...covered, ...partly, ...missing].map((g, i) => el("i", { className: `mini ${g.status}`, style: `--i:${i}` })))),
    el("div", { className: "gaps-lists" }, el("div", { className: "stack" }, group("Not in the deck", missing), group("Only partly there", partly)),
      group("In the deck", covered)));
}

export function numbersSection(report, goToFinding) {
  const FIRST = 14;
  let all = report.numbers.length <= FIRST + 4;
  const body = el("tbody");
  const more = el("button", { type: "button", className: "more", onclick: () => { all = true; draw(); } });
  const none = el("p", { className: "none", role: "status" });
  const filter = el("input", { type: "search", placeholder: "Find a number or a word", "aria-label": "Find in the numbers", oninput: () => draw() });

  const kindOf = (id) => KINDS[report.findings.find((f) => f.id === id)?.kind];
  const when = (r) => [r.period, ["actual", "other", "price"].includes(r.kind) ? "" : r.kind].filter(Boolean).join(", ");
  const draw = () => {
    // "slide 7" means that slide. Any other word may be anywhere in the row.
    let page = null;
    const words = filter.value.toLowerCase().replace(/\bslide\s*(\d+)\b/, (_, n) => { page = +n; return " "; }).split(/\s+/).filter(Boolean);
    const found = report.numbers.filter((r) => {
      const text = `${r.metric} ${r.value} ${r.period} ${r.kind} ${r.quote} slide`.toLowerCase();
      return (page === null || r.page === page) && words.every((w) => text.includes(w));
    });
    const rows = all || filter.value.trim() ? found : found.slice(0, FIRST);
    body.replaceChildren(...rows.map((r, i) => {
      const start = r.metric !== rows[i - 1]?.metric;
      const size = start ? rows.slice(i).findIndex((o) => o.metric !== r.metric) : 0;
      const kind = r.finding && kindOf(r.finding);
      return el("tr", { className: start ? "start" : "" },
        start && el("th", { scope: "rowgroup", rowSpan: size < 0 ? rows.length - i : size }, r.metric),
        el("td", { className: "value" }, r.value, when(r) && el("span", { className: "when-small" }, when(r)), kind && el("button", { type: "button", className: "in-problem", style: `--flag:var(--${kind.color})`, onclick: () => goToFinding(r.finding) }, kind.name)),
        el("td", { className: "words" }, el("q", {}, r.quote)),
        el("td", { className: "when" }, when(r)), el("td", {}, slideLink(report, r)));
    }));
    more.hidden = rows.length === found.length;
    more.textContent = `Show all ${found.length} numbers`;
    none.textContent = found.length ? "" : `No number in this deck matches "${filter.value}".`;
  };
  draw();
  return el("section", { className: "numbers", id: "numbers" },
    el("div", { className: "numbers-head" }, el("h2", {}, "Every number in the deck"), filter,
      el("a", { href: `/api/decks/${report.source}/numbers.csv` }, "Download for Excel")),
    el("div", { className: "table-box" }, el("table", {}, el("thead", {}, el("tr", {}, ["What it measures", "Value", "Exact words", "When", "Slide"].map((h) => el("th", { scope: "col" }, h)))), body)),
    none, more);
}

export function questionsSection(report) {
  if (!report.questions.length) return "";
  const copy = el("button", { type: "button", className: "button", onclick: async () => {
    const text = report.questions.map((q, i) => `${i + 1}. ${q.text}`).join("\n");
    try {
      await navigator.clipboard.writeText(`Questions about ${report.deck.name}\n\n${text}\n`);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Your browser blocked copying";
    }
    setTimeout(() => { copy.textContent = "Copy all questions"; }, 2200);
  } }, "Copy all questions");
  return el("section", { className: "questions", id: "questions" },
    el("div", { className: "questions-head" }, el("h2", {}, "What to ask the founder"),
      el("p", {}, "Made from the problems and the gaps above, most important first."), copy),
    el("ol", { className: "paper" }, report.questions.map((q) => el("li", {}, el("p", {}, q.text),
      q.pages.length ? el("p", { className: "refs" }, q.pages.map((page) => el("button", { type: "button", onclick: () => openSlide(report, page) }, `Slide ${page}`))) : null))));
}
