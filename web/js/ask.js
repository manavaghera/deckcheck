// Ask the deck: the slides the search found are dealt first, then the answer from those slides.
import { el, openSlide, shape } from "./slides.js";

const IDEAS = ["How fast is it growing?", "Who are the competitors?", "What does a new customer cost?", "How will the money be spent?"];

export function askSection(report, searches) {
  const talks = el("ol", { className: "talks", "aria-live": "polite" }, report.asked.map((a) => talk(report, a, searches)));
  const section = el("section", { className: "ask-deck felt", id: "ask" }, el("h2", {}, "Ask the deck"),
    el("p", {}, "A search picks the best slides, and the AI answers from those alone. If the deck doesn't say it, neither does the answer."));
  if (!report.has_slides) {
    section.append(el("p", { className: "ask-note" }, "These answers were saved with the example. To ask your own questions, check the PDF first."),
      el("button", { className: "button", type: "button", "data-choose": "" }, "Choose a PDF"), talks);
    return section;
  }
  const input = el("input", { type: "text", name: "question", required: true, minLength: 3, maxLength: 300, autocomplete: "off",
    placeholder: "What do you want to know?", "aria-label": "Your question" });
  const send = el("button", { className: "button", type: "submit" }, "Ask");
  const problem = el("p", { className: "problem", role: "alert", hidden: true });
  const form = el("form", { className: "ask-form", onsubmit: async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (question.length < 3 || send.disabled) return;
    send.disabled = true;
    problem.hidden = true;
    const waiting = el("li", { className: "talk" });
    talks.prepend(waiting);
    try {
      await listen(report.deck.id, question, (reply) => {
        if (reply.type === "found") waiting.replaceChildren(...parts(report, { question, search: reply.search }, searches));
        if (reply.type === "answer") {
          waiting.replaceChildren(...parts(report, reply, searches, true));
          searches.add(reply.search);
        }
      });
      input.value = "";
    } catch (error) {
      waiting.remove();
      problem.textContent = error.message;
      problem.hidden = false;
    } finally {
      send.disabled = false;
    }
  } }, input, send);
  const ideas = el("div", { className: "ideas" }, IDEAS.map((idea) => el("button", { type: "button",
    onclick: () => { if (!send.disabled) { input.value = idea; form.requestSubmit(); } } }, idea)));
  section.append(form, ideas, problem, talks);
  return section;
}

/** The server sends two messages: what the search found, then the answer. */
async function listen(id, question, onReply) {
  let answer;
  try {
    answer = await fetch(`/api/decks/${id}/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
  } catch {
    throw new Error("Could not reach the server. Is it still running?");
  }
  if (!answer.ok) {
    const { detail } = await answer.json();
    throw new Error(typeof detail === "string" ? detail : "Ask a question of 3 to 300 letters.");
  }
  const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "", done = false;
  for (;;) {
    const { value, done: end } = await reader.read();
    text += value || "";
    const lines = text.split("\n\n");
    text = lines.pop();
    for (const line of lines.filter((l) => l.startsWith("data: "))) {
      const reply = JSON.parse(line.slice(6));
      if (reply.type === "error") throw new Error(reply.message);
      onReply(reply);
      done ||= reply.type === "answer";
    }
    if (end) break;
  }
  if (!done) throw new Error("The answer was cut off. Ask again.");
}

const talk = (report, answer, searches) => el("li", { className: "talk" }, parts(report, answer, searches, true));

function parts(report, { question, answer, evidence = [], unchecked = [], search }, searches, still = false) {
  const words = el("div", { className: "reply" }, el("h3", {}, question),
    answer === undefined ? el("p", { className: "reading" }, `Reading ${search.chunks.length} pieces of the deck`)
      : [el("p", { className: "said" }, answer),
        unchecked.length ? el("p", { className: "careful" }, `Check this: ${unchecked.join(", ")} is not in the quoted words.`) : null,
        el("ul", { className: "quotes" }, evidence.map((q) => el("li", {}, el("button", { type: "button", onclick: () => openSlide(report, q.page, [q]) },
          el("q", {}, q.quote), el("span", { className: "slide-ref" }, `Slide ${q.page}`))))),
        el("button", { className: "slide-ref", type: "button", onclick: () => searches.show(search) }, "See the pieces it read")]);
  return [words, hand(report, search.chunks, still)];
}

/** The found slides held like a hand of cards. The ones the answer used stand up. */
function hand(report, chunks, still) {
  const slides = new Map();
  for (const { page, used } of chunks) slides.set(page, slides.get(page) || used);
  const middle = (slides.size - 1) / 2;
  return el("div", { className: "held-hand" }, el("div", { className: `hand${still ? " still" : ""}`, style: `--count:${slides.size}` }, [...slides].map(([page, used], i) =>
    el("button", { type: "button", className: used ? "used" : "", style: `--i:${i};--turn:${i - middle};--ratio:${shape(report.pages[page - 1].ratio)}`,
      "aria-label": `Open slide ${page}${used ? ", used in the answer" : ""}`,
      onclick: () => openSlide(report, page, chunks.filter((c) => c.page === page).map((c) => ({ page, quote: c.text, boxes: [] }))) },
    report.has_slides ? el("img", { src: `/api/decks/${report.deck.id}/pages/${page}/small.webp`, alt: "", loading: "lazy", decoding: "async" })
      : el("span", { className: "blank" }, chunks.find((c) => c.page === page).text.split("\n").slice(0, 4).join("\n")),
    el("span", { className: "hand-no" }, String(page))))));
}
