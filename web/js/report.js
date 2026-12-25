// The finished report.
import { KINDS, Pile, bySlide, el, openSlide, quotesOn, shape } from "./slides.js";
import { askSection } from "./ask.js";
import { gapsSection, numbersSection, questionsSection } from "./extras.js";
import { Searches } from "./searches.js";

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const join = (parts) => (parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`);

export function renderReport(root, report, id) {
  report.source = id;
  const searches = new Searches(report);
  const problems = findings(report);
  root.replaceChildren(top(report, id), problems, fine(report), gapsSection(report), numbersSection(report, problems.goTo),
    questionsSection(report), askSection(report, searches), searches.section, foot(report));
}

function top(report, id) {
  const count = (...kinds) => report.findings.filter((f) => kinds.includes(f.kind)).length;
  const parts = [[count("conflict"), "number with two values", "numbers with two values"], [count("maths"), "sum that doesn't work", "sums that don't work"],
    [count("contradiction"), "contradiction"], [count("claim"), "claim without enough proof", "claims without enough proof"]]
    .filter(([n]) => n).map(([n, one, many]) => plural(n, one, many));
  return el("header", { className: "top felt" },
    el("div", { className: "top-words" },
      el("h1", {}, report.deck.name),
      el("p", {}, parts.length ? `${plural(report.deck.pages, "slide")} checked. Found ${join(parts)}.`
        : `${plural(report.deck.pages, "slide")} checked. Nothing in it disagrees with itself.`),
      jump(report),
      el("p", { className: "downloads" }, el("a", { href: `/api/decks/${id}/report.md` }, "Download the report"),
        el("a", { href: `/api/decks/${id}/report`, target: "_blank", rel: "noopener" }, "View the raw data"))),
    // One size for all three numbers, set by the longest one.
    el("div", { className: "spots", style: `--len:${Math.max(6, ...report.figures.map((f) => f.best?.value.length || 0))}` },
      report.figures.map((f) => spot(report, f))),
    rail(report));
}

/** Straight to a part of the report. Buttons, because the address bar's # is used for the pages. */
function jump(report) {
  const missing = report.gaps.filter((g) => g.status === "missing").length;
  const places = [["problems", "Problems", report.findings.length], ["gaps", "Left out", missing], ["numbers", "Numbers", report.numbers.length],
    ["questions", "Questions for the founder", report.questions.length], ["ask", "Ask the deck", null], ["searches", "RAG: what the AI read", null]];
  return el("nav", { className: "jump", "aria-label": "Parts of this report" }, places.filter(([, , n]) => n !== 0).map(([id, name, n]) =>
    el("button", { type: "button", className: id === "searches" ? "key" : "", onclick: () => document.getElementById(id).scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }) },
      name, n && el("b", {}, String(n)))));
}

/** A place printed on the table. If the number isn't in the deck, the place stays empty. */
function spot(report, figure) {
  const { best, title } = figure;
  // "Revenue" says nothing new under the title "Revenue", so only the rest is shown.
  const about = (f) => { const text = [f.label.toLowerCase() === title.toLowerCase() ? "" : f.label, f.period].filter(Boolean).join(", "); return text.charAt(0).toUpperCase() + text.slice(1); };
  const lower = (text) => (/^[A-Z][a-z]/.test(text) ? text.charAt(0).toLowerCase() + text.slice(1) : text);
  const tag = (f) => (f.kind === "actual" || figure.id === "ask" ? "" : f.kind.charAt(0).toUpperCase() + f.kind.slice(1));
  const others = figure.others.slice(0, 3).map((o) => el("li", {}, el("button", { type: "button", onclick: () => openSlide(report, o.evidence.page, [o.evidence]) },
    el("span", {}, "Also ", el("b", {}, o.value), ` ${[lower(about(o)), tag(o).toLowerCase()].filter(Boolean).join(", ")}`), el("span", { className: "slide-ref" }, `Slide ${o.evidence.page}`))));
  return el("section", { className: "spot-wrap" },
    el("div", { className: "spot" },
      best ? el("button", { className: "answer", type: "button", onclick: () => openSlide(report, best.evidence.page, [best.evidence]) },
        el("span", { className: "answer-top" }, el("h2", {}, title), tag(best) && el("span", { className: "tag" }, tag(best))),
        el("strong", {}, best.value), about(best) && el("span", { className: "about" }, about(best)),
        el("span", { className: "source" }, el("q", {}, best.evidence.quote), el("span", { className: "slide-ref" }, `Slide ${best.evidence.page}`)))
        : el("div", { className: "nothing" }, el("h2", {}, title), el("strong", {}, "Not in this deck"),
          el("p", {}, figure.lost_quotes ? "The AI gave an answer, but its quote isn't on any slide, so it was thrown out." : "Ask the founder for it."))),
    el("div", { className: "spot-more" }, figure.note && el("p", {}, figure.note),
      others.length ? el("ul", { className: "others", "aria-label": `Other values for ${title.toLowerCase()}` }, others) : null));
}

/** All slides standing in a row like files in a drawer, with a flag on each one that has a problem. */
function rail(report) {
  const flags = new Map();
  for (const finding of report.findings) {
    for (const { page } of bySlide({ evidence: finding.evidence })) flags.set(page, [...(flags.get(page) || []), KINDS[finding.kind].color]);
  }
  return el("div", { className: "rail-box" }, el("div", { className: "rail", style: `--count:${report.pages.length}` },
    report.pages.map(({ page, ratio }, i) => {
      const colors = flags.get(page) || [];
      return el("button", { className: `file${colors.length ? " flagged" : ""}`, type: "button", style: `--i:${i};--ratio:${shape(Math.max(ratio, 4 / 3))}`,
        "aria-label": `Slide ${page}${colors.length ? `, ${plural(colors.length, "problem")}` : ""}`,
        onclick: () => openSlide(report, page, quotesOn(report, page)) },
      el("span", { className: "tabs" }, colors.slice(0, 5).map((c) => el("i", { style: `background:var(--${c})` }))),
      report.has_slides ? el("img", { src: `/api/decks/${report.deck.id}/pages/${page}/small.webp`, alt: "", loading: "lazy", decoding: "async" })
        : el("span", { className: "blank" }, String(page)));
    })));
}

function findings(report) {
  const section = el("section", { className: "findings", id: "problems", "aria-label": "Problems" });
  section.goTo = () => {};
  if (!report.findings.length) {
    section.append(el("div", { className: "wide" }, el("h2", {}, "No problems found"),
      el("p", {}, "The numbers agree with each other and the big claims have proof. That doesn't make them true, so still ask for the source.")));
    return section;
  }
  const held = el("div", { className: "pile", style: `--ratio:${shape(report.pages[0].ratio)}` });
  const pile = new Pile(held, report);
  const items = report.findings.map((f) => finding(report, f, (page) => pile.show(f, page)));
  const list = el("div", { className: "list" }, items);

  const watch = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      items.forEach((item) => item.classList.toggle("active", item === entry.target));
      pile.show(report.findings[items.indexOf(entry.target)]);
    }
  }, { rootMargin: matchMedia("(max-width: 860px)").matches ? "-52% 0px -46%" : "-46% 0px -52%" });
  items.forEach((item) => watch.observe(item));
  pile.show(report.findings[0]);
  items[0].classList.add("active");

  const names = [["all", "All", null], ["conflict", "Two values", "red"], ["maths", "Sums", "blue"], ["contradiction", "Contradictions", "red"], ["claim", "Claims", "yellow"]];
  section.goTo = (id) => {
    filters[0].click();                          // it may be hidden by a filter
    items[report.findings.findIndex((f) => f.id === id)]?.scrollIntoView({ block: "center" });
  };
  const filters = names.map(([kind, name, color]) => {
    const n = kind === "all" ? items.length : report.findings.filter((f) => f.kind === kind).length;
    return n ? el("button", { type: "button", "aria-pressed": String(kind === "all"), onclick: (event) => {
      filters.forEach((b) => b?.setAttribute("aria-pressed", String(b === event.currentTarget)));
      items.forEach((item, i) => { item.hidden = kind !== "all" && report.findings[i].kind !== kind; });
      const first = items.find((item) => !item.hidden);
      items.forEach((item) => item.classList.toggle("active", item === first));
      pile.show(report.findings[items.indexOf(first)]);
    } }, color && el("i", { style: `background:var(--${color})` }), `${name} ${n}`) : null;
  });
  section.append(el("div", { className: "findings-head" }, el("h2", {}, "What doesn't hold up"),
    el("div", { className: "filters", role: "group", "aria-label": "Show" }, filters)),
  el("div", { className: "sides" }, list, el("div", { className: "holder" }, held)));
  return section;
}

function finding(report, f, look) {
  const kind = KINDS[f.kind];
  const name = f.verdict === "partly backed up" ? "Partly proven" : kind.name;
  const quotes = [...f.evidence.map((q) => [q, ""]), ...(f.proof || []).map((q) => [q, f.kind === "contradiction" ? "But the deck also says" : "Closest thing to proof"])];
  return el("article", { className: "finding", style: `--flag:var(--${kind.color})` },
    el("p", { className: "kind" }, name), el("h3", {}, f.title), values(f), el("p", {}, f.explanation),
    el("ul", { className: "quotes" }, quotes.map(([q, lead]) => el("li", {}, lead && el("span", {}, lead),
      el("button", { type: "button", onclick: () => look(q.page) }, el("q", {}, q.quote), el("span", { className: "slide-ref" }, `Slide ${q.page}`))))),
    f.ask_for && el("p", { className: "ask" }, el("b", {}, "Ask the founder for: "), f.ask_for));
}

/** Two numbers set so that their width shows their size: a bigger number is literally wider. */
function values(f) {
  let pair;
  if (f.kind === "conflict") pair = f.evidence.map((e) => [e.value, `Slide ${e.page}`]);
  if (f.kind === "maths") pair = [[f.calc.split(" = ")[1], f.calc.split(" = ")[0]], [f.expected, `Slide ${f.evidence.at(-1).page}`]];
  if (!pair) return null;
  const size = pair.map(([value]) => rough(value)), most = Math.max(...size) || 1;
  const longest = Math.max(...pair.map(([value]) => value.length));
  return el("dl", { className: "values" }, pair.map(([value, from], i) => el("div", {}, el("dt", {}, from),
    el("dd", { style: `--w:${Math.max(62, Math.round(125 * size[i] / most))};--len:${longest}` }, value))));
}

function rough(text) {
  const n = parseFloat(text.replace(/,/g, "").match(/\d+(\.\d+)?/)?.[0] || "1");
  const scale = /(billion|bn?\b)/i.test(text) ? 1e9 : /(million|mm?\b)/i.test(text) ? 1e6 : /(thousand|k\b)/i.test(text) ? 1e3 : 1;
  return n * scale;
}

function fine(report) {
  const { sums, claims, different_dates: dates } = report.fine;
  if (!sums.length && !claims.length && !dates.length) return "";
  const row = (title, text, pages) => el("li", {}, el("h3", {}, title), el("p", {}, text),
    el("p", { className: "refs" }, pages.map((page) => el("button", { type: "button", onclick: () => openSlide(report, page, quotesOn(report, page)) }, `Slide ${page}`))));
  const unique = (list) => [...new Set(list.map((e) => e.page))];
  return el("section", { className: "fine" }, el("h2", {}, "Checked, and fine"), el("ul", {},
    sums.map((s) => row(s.title, s.explanation, unique(s.evidence))),
    claims.map((c) => row(c.title, c.explanation, unique([...c.evidence, ...c.proof]))),
    dates.map((d) => row(d.metric[0].toUpperCase() + d.metric.slice(1), `${join(d.places.map((p) => p.value))}. ${d.reason}`, unique(d.places)))));
}

function foot(report) {
  const { made, counts, quotes } = report;
  return el("footer", { className: "foot felt" },
    el("p", {}, `Read by ${join(made.models) || "a test model"}. ${plural(counts.chunks, "piece")}, ${plural(counts.numbers, "number")} compared, ` +
      `${plural(quotes.kept, "quote")} checked. ${counts.picture_slides ? `${plural(counts.picture_slides, "slide")} read from pictures.` : ""}`),
    el("p", {}, "This finds problems inside the deck. It doesn't check the outside world, so a claim with proof can still be wrong."),
    el("div", { className: "foot-go" }, el("button", { className: "button", type: "button", "data-choose": "" }, "Check another PDF"),
      el("a", { href: "#/decks" }, "Your decks")));
}
