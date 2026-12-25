// Start-up, moving between views, and taking the PDF.
import { Story } from "./story.js";

const $ = (selector, root = document) => root.querySelector(selector);
const views = { home: $("#home"), working: $("#working"), report: $("#report"), decks: $("#decks") };
const HOME_TITLE = document.title;
const GONE = "Could not reach the server. Is it still running?";
const story = new Story(views.home);
const file = $("#file");
let status = { key: true, sample: false, max_mb: 40 };
let working;                              // loaded when first needed, so the first page stays light
let fresh = null;                         // the deck that was just uploaded. Kept for this tab, so a reload goes on
let sent = null;                          // its file, for another try if the check fails
try { fresh = JSON.parse(sessionStorage.getItem("fresh")); } catch { /* nothing kept */ }

function show(name) {
  document.body.dataset.view = name;
  for (const [key, view] of Object.entries(views)) view.hidden = key !== name;
  if (name === "home") story.start(); else story.stop();
}

async function route() {
  const [, place, id] = location.hash.split("/");
  document.querySelector("dialog[open]")?.close();
  $("[data-problem]", views.home).hidden = true;
  try {
    if (place === "working" && fresh?.id === id) return await check(fresh);
    if (place === "example") return await openReport("sample");
    if (place === "deck" && id) return await openReport(id);
    if (place === "decks") return await openDecks();
  } catch (error) {
    console.error(error);
    return complain(GONE);
  }
  document.title = HOME_TITLE;
  show("home");
}

async function openReport(id) {
  const { renderReport } = await import("./report.js");
  const answer = await fetch(`/api/decks/${encodeURIComponent(id)}/report`);
  if (!answer.ok) return complain((await answer.json()).detail);
  const report = await answer.json();
  show("report");
  scrollTo(0, 0);
  document.title = `${report.deck.name}, checked`;
  renderReport(views.report, report, id);
}

async function openDecks() {
  const { renderDecks } = await import("./decks.js");
  document.title = "Your decks";
  await renderDecks(views.decks, showDecksLink);
  show("decks");
  scrollTo(0, 0);
}

const showDecksLink = (count) => document.querySelectorAll("[data-decks]").forEach((link) => { link.hidden = !count; });

async function check(deck) {
  const { Working } = await import("./working.js");
  working ??= new Working(views.working);
  show("working");
  scrollTo(0, 0);
  document.title = `Checking ${deck.name}`;
  try {
    await working.follow(deck);
    refresh();
    if (location.hash === `#/working/${deck.id}`) location.replace(`#/deck/${deck.id}`);
  } catch { refresh(); /* the working view already says what went wrong. The deck is in the list now */ }
}

function complain(message) {
  history.replaceState(null, "", "#/");    // the address must match what is on the screen
  document.title = HOME_TITLE;
  show("home");
  scrollTo({ top: 0 });
  const box = $("[data-problem]", views.home);
  box.textContent = message;
  box.hidden = false;
}

async function refresh() {
  try {
    status = await (await fetch("/api/status")).json();
    document.querySelectorAll("[data-example]").forEach((el) => { el.hidden = !status.sample; });
    showDecksLink(status.decks);
  } catch { /* the upload itself will say if the server is gone */ }
}

async function upload(pdf) {
  sent = pdf;
  $("[data-problem]", views.home).hidden = true;
  if (!status.key) await refresh();
  if (!status.key) return complain("There's no Gemini key yet. Add one to the .env file, then try again.");
  if (pdf.type !== "application/pdf" && !/\.pdf$/i.test(pdf.name)) return complain("That file isn't a PDF. Export the deck as a PDF and try again.");
  if (pdf.size > status.max_mb * 1048576) return complain(`That PDF is over ${status.max_mb} MB. Export a smaller version and try again.`);
  const body = new FormData();
  body.append("file", pdf);
  document.body.classList.add("sending");
  try {
    const answer = await fetch("/api/decks", { method: "POST", body });
    const data = await answer.json();
    if (!answer.ok) return complain(data.detail);
    fresh = data;
    try { sessionStorage.setItem("fresh", JSON.stringify(data)); } catch { /* only a reload needs it */ }
    if (location.hash === `#/working/${data.id}`) route(); else location.hash = `#/working/${data.id}`;
  } catch {
    complain(GONE);
  } finally {
    document.body.classList.remove("sending");
    file.value = "";
  }
}

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-choose]")) file.click();
  if (event.target.closest("[data-retry]")) { if (sent) upload(sent); else file.click(); }
});
file.addEventListener("change", () => file.files[0] && upload(file.files[0]));

let depth = 0;
const carriesFile = (event) => event.dataTransfer?.types.includes("Files");
addEventListener("dragenter", (event) => { if (carriesFile(event)) { depth++; document.body.classList.add("dragging"); } });
addEventListener("dragleave", (event) => { if (carriesFile(event) && --depth <= 0) { depth = 0; document.body.classList.remove("dragging"); } });
addEventListener("dragover", (event) => { if (carriesFile(event)) event.preventDefault(); });
addEventListener("drop", (event) => {
  if (!carriesFile(event)) return;
  event.preventDefault();
  depth = 0;
  document.body.classList.remove("dragging");
  if (event.dataTransfer.files[0]) upload(event.dataTransfer.files[0]);
});

addEventListener("hashchange", route);
route();
refresh();
