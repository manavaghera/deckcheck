// Decks checked before on this computer.
import { el } from "./slides.js";

const day = (at) => new Date(at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

export async function renderDecks(root, onChange) {
  const answer = await fetch("/api/decks");
  const decks = answer.ok ? await answer.json() : [];
  onChange(decks.length);
  root.replaceChildren(el("div", { className: "shelf felt" }, el("h1", {}, "Decks you've checked"),
    decks.length ? el("ul", {}, decks.map((deck, i) => box(root, deck, i, onChange)))
      : el("p", {}, "Nothing here yet. Every deck you check is kept on this computer, so you can open it again."),
    el("button", { className: "button", type: "button", "data-choose": "" }, "Check a PDF")));
}

function box(root, deck, i, onChange) {
  const names = { revenue: "Revenue", users: "Users", ask: "Asking for" };
  const foot = el("p", { className: "box-foot" });
  const calm = () => foot.replaceChildren(`${day(deck.at)} `, el("button", { type: "button", onclick: ask, "aria-label": `Remove ${deck.name}` }, "Remove"));
  const ask = () => {
    foot.replaceChildren("Delete the PDF and everything saved about it? ", el("button", { type: "button", onclick: remove }, "Delete"), " ", el("button", { type: "button", onclick: calm }, "Keep"));
    foot.querySelector("button:last-child").focus();      // on "Keep", so pressing Enter twice deletes nothing
  };
  const remove = async () => {
    try {
      const answer = await fetch(`/api/decks/${deck.id}`, { method: "DELETE" });
      if (answer.ok || answer.status === 404) return await renderDecks(root, onChange);
      foot.replaceChildren((await answer.json()).detail);
    } catch { foot.replaceChildren("Could not reach the server, so nothing was deleted."); }
  };
  calm();
  const pile = el("span", { className: "box-pile" }, el("i"), el("i"),
    el("img", { src: `/api/decks/${deck.id}/pages/1/small.webp`, alt: "", loading: "lazy", decoding: "async" }));
  // A check that failed leaves its PDF here. There is nothing to open, but it can be removed.
  if (deck.unfinished) {
    return el("li", { style: `--i:${i}` }, el("div", { className: "box" }, pile), el("h2", {}, deck.name),
      el("p", {}, "There is no report for this deck, because its check didn't finish or an older version made it. Check the PDF again to get one."), foot);
  }
  return el("li", { style: `--i:${i}` },
    el("a", { className: "box", href: `#/deck/${deck.id}`, "aria-label": `Open ${deck.name}` }, pile),
    el("h2", {}, el("a", { href: `#/deck/${deck.id}` }, deck.name)),
    el("p", {}, `${deck.pages} slides, ${deck.problems === 1 ? "1 problem" : `${deck.problems} problems`}`),
    el("dl", {}, Object.entries(names).map(([id, name]) => el("div", {}, el("dt", {}, name),
      deck.figures[id] ? el("dd", {}, deck.figures[id]) : el("dd", { className: "absent" }, "not in the deck")))),
    foot);
}
