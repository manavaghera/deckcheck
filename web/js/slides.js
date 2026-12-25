// Slides with the quoted words highlighted: the pile next to the findings, and the full-size view.

export const KINDS = {
  conflict: { color: "red", name: "Two values" },
  contradiction: { color: "red", name: "Contradicts itself" },
  maths: { color: "blue", name: "Sum doesn't work" },
  claim: { color: "yellow", name: "Not proven" },
};

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "style") node.style.cssText = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

/** The shape a slide gets in a small picture. A web page saved as one very long slide is cut off, or it would fill the screen. */
export const shape = (ratio) => Math.min(Math.max(ratio, .7), 2.4);

/** One slide, with highlighter strokes over the quotes. Without the PDF it shows the words instead.
    `least` is the most upright shape there is room for. A taller slide scrolls inside its card, starting at the quote. */
export function slideCard(report, page, quotes = [], least = .7) {
  const info = report.pages[page - 1] || { ratio: 16 / 9 };
  const tall = info.ratio < least;
  const card = el("div", { className: "slide", style: `--ratio:${tall ? least : info.ratio}` });
  if (!report.has_slides) {
    card.classList.add("slide--words");
    card.append(...quotes.map((q) => el("p", {}, el("mark", { className: "lit" }, q.quote))),
      el("span", { className: "slide-no" }, `Slide ${page}`));
    return card;
  }
  const sheet = tall ? el("div", { className: "sheet", style: `--ratio:${info.ratio}` }) : card;
  if (tall) {
    card.classList.add("slide--tall");
    card.append(sheet);
    const [first] = quotes.flatMap((q) => q.boxes || []);
    if (first) requestAnimationFrame(() => { card.scrollTop = first[1] * sheet.offsetHeight - card.clientHeight * .3; });
  }
  sheet.append(el("img", { src: `/api/decks/${report.deck.id}/pages/${page}/large.webp`, decoding: "async",
    alt: `Slide ${page}${quotes.length ? `. Quoted: ${quotes.map((q) => q.quote).join("; ")}` : ""}` }));
  let n = 0;
  // Two layers: see-through ink that keeps the words readable, and a ring that shows on dark boxes too.
  const ink = el("div", { className: "ink" });
  const rings = el("div", { className: "rings" });
  for (const quote of quotes) {
    for (const [left, top, width, height] of quote.boxes || []) {
      const style = `left:${left * 100 - .5}%;top:${top * 100}%;width:${width * 100 + 1}%;height:${height * 100}%;--n:${n++}`;
      ink.append(el("i", { className: "stroke", style }));
      rings.append(el("i", { className: "stroke", style }));
    }
  }
  if (n) sheet.append(ink, rings);
  if (quotes.length && !n) card.append(el("span", { className: "slide-note" }, "Read off the picture on this slide"));
  return card;
}

/** Group a finding's quotes by slide, in reading order. */
export function bySlide(finding) {
  const pages = new Map();
  for (const quote of [...finding.evidence, ...(finding.proof || [])]) {
    if (!pages.has(quote.page)) pages.set(quote.page, []);
    if (!pages.get(quote.page).some((q) => q.quote === quote.quote)) pages.get(quote.page).push(quote);
  }
  return [...pages.entries()].map(([page, quotes]) => ({ page, quotes }));
}

/** The slides of the finding you're reading, held up in 3D. The one in front is the one in focus. */
export class Pile {
  constructor(root, report) {
    this.root = root;
    this.report = report;
    this.id = null;
  }

  show(finding, page) {
    if (this.id !== finding.id) {
      this.id = finding.id;
      this.slides = bySlide(finding).slice(0, 4);
      const old = [...this.root.children];
      old.forEach((node) => { node.classList.add("leaving"); setTimeout(() => node.remove(), 380); });
      this.cards = this.slides.map(({ page: number, quotes }, i) => {
        const holder = el("button", { className: "held entering", type: "button", title: `Open slide ${number}`,
          style: `--n:${i}`, onclick: () => (this.front === i ? openSlide(this.report, number, quotes) : this.focus(i)) },
        slideCard(this.report, number, quotes, 4 / 3), el("span", { className: "held-no" }, `Slide ${number}`));
        this.root.append(holder);
        return holder;
      });
      this.root.offsetWidth;                       // start from the entering position
      this.cards.forEach((card) => card.classList.remove("entering"));
      this.focus(0);
    }
    const wanted = this.slides.findIndex((s) => s.page === page);
    if (wanted >= 0) this.focus(wanted);
  }

  focus(front) {
    this.front = front;
    const n = this.cards.length;
    this.cards.forEach((card, i) => {
      card.style.setProperty("--back", (i - front + n) % n);
      card.classList.toggle("front", i === front);
    });
  }
}

const box = document.querySelector("#slide");
let turn = () => {};                             // one slide back (-1) or on (1) from the open one

export function openSlide(report, page, quotes = []) {
  const last = report.pages.length;
  const go = (to) => { if (to >= 1 && to <= last) openSlide(report, to, quotesOn(report, to)); };
  const inUse = box.open && document.activeElement.dataset.go;
  const button = (name, text, off, onclick) => el("button", { type: "button", "data-go": name, disabled: off, onclick }, text);
  const buttons = [button("back", "Previous", page <= 1, () => go(page - 1)), button("on", "Next", page >= last, () => go(page + 1)),
    button("close", "Close", false, () => box.close())];
  box.replaceChildren(el("header", {}, el("h2", {}, `Slide ${page}`), el("nav", {}, buttons)), slideCard(report, page, quotes));
  turn = (step) => go(page + step);
  if (!box.open) box.showModal();
  // The buttons are new ones now, so the one in use gets the focus back. At the last slide its neighbour does.
  else if (inUse) (buttons.find((b) => b.dataset.go === inUse && !b.disabled) || buttons.find((b) => !b.disabled)).focus();
}
addEventListener("keydown", (event) => {
  if (box.open && event.key === "ArrowLeft") turn(-1);
  if (box.open && event.key === "ArrowRight") turn(1);
});
box.addEventListener("click", (event) => { if (event.target === box) box.close(); });

/** Every quote the report uses on one slide. */
export function quotesOn(report, page) {
  const all = [...report.findings.flatMap((f) => [...f.evidence, ...(f.proof || [])]),
    ...report.figures.flatMap((f) => (f.best ? [f.best.evidence] : []))];
  const seen = new Set();
  return all.filter((q) => q.page === page && !seen.has(q.quote) && seen.add(q.quote));
}
