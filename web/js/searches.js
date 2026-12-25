// What the search returned for each question: the pieces the AI was allowed to read.
import { el, openSlide } from "./slides.js";

export class Searches {
  constructor(report) {
    this.report = report;
    this.buttons = new Map();
    const row = (name, searches) => el("div", { role: "group", "aria-label": name, hidden: !searches.length }, el("span", {}, name), searches.map((s) => this.button(s)));
    this.mine = row("You asked", report.asked.map((a) => a.search));
    this.group = el("div", { className: "asks" }, row("Questions", report.searches),
      row("Proof for", report.findings.filter((f) => f.search).map((f) => ({ ...f.search, claim: true }))),
      row("Checklist", report.gaps.map((g) => g.search)), this.mine);
    this.pieces = el("ol", { className: "pieces", "aria-live": "polite" });
    this.asked = el("p", { className: "asked" });
    const { rejected } = report.quotes;
    this.section = el("section", { className: "searches felt", id: "searches" },
      el("h2", {}, "RAG: what the AI read"),
      el("p", {}, "RAG means search first, answer second. The deck is cut into pieces, a search picks the best ones for each question, and the AI answers from those and nothing else. A yellow flag marks the ones it quoted."),
      this.group, this.asked, this.pieces,
      rejected.length ? el("div", { className: "thrown" }, el("h3", {}, "Quotes thrown out"),
        el("p", {}, "The AI gave these, but the words aren't on the slides."),
        el("ul", {}, rejected.map((r) => el("li", {}, el("s", {}, short(r.quote)), ` for ${r.for}, slide ${r.page}`)))) : null);
    this.pick(report.searches[0]);
  }

  button(search) {
    const node = el("button", { type: "button", "aria-pressed": "false", onclick: () => this.pick(search) }, search.question);
    this.buttons.set(search.question, { node, search });
    return node;
  }

  /** A question that was just asked. */
  add(search) {
    const known = this.buttons.get(search.question);
    if (known) known.search = search; else this.mine.append(this.button(search));
    this.mine.hidden = false;
  }

  show(search) {
    this.pick(search);
    this.section.scrollIntoView();
  }

  pick({ question }) {
    const { node, search } = this.buttons.get(question);
    this.buttons.forEach((b) => b.node.setAttribute("aria-pressed", String(b.node === node)));
    const used = search.chunks.filter((c) => c.used).length;
    this.asked.textContent = search.claim
      ? `Searched for proof of "${question}". ${used ? `${used} of ${search.chunks.length} pieces had something to do with it.` : "None of these pieces back it up."}`
      : `Searched for ${search.queries.map((q) => `"${q}"`).join(", ")}. The answer used ${used} of these ${search.chunks.length} pieces.`;
    this.pieces.replaceChildren(...search.chunks.map((chunk, i) => piece(this.report, chunk, i)));
  }
}

const short = (text) => (text.length > 160 ? `${text.slice(0, 160)}...` : text);

function piece(report, chunk, i) {
  const match = Math.round(chunk.score * 100);
  return el("li", { className: `piece${chunk.used ? " used" : ""}`, style: `--n:${i}` },
    el("button", { type: "button", className: "slide-ref", onclick: () => openSlide(report, chunk.page, [{ page: chunk.page, quote: chunk.text, boxes: [] }]) }, `Slide ${chunk.page}`),
    el("p", {}, chunk.text),
    el("p", { className: "match" }, el("meter", { min: 0, max: 100, value: match, "aria-label": "Match" }), `Match ${match}%`,
      el("span", {}, `Meaning ${chunk.meaning.toFixed(2)}, words ${chunk.words.toFixed(1)}`)));
}
