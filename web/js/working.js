// While a deck is being checked: its real slides are dealt on to the table as they are read.
import { Table, calm, onTable, stacked } from "./table.js";

const STEPS = [["read", "Read the slides"], ["cut", "Cut them into pieces"], ["numbers", "Find revenue, users and the ask"],
  ["compare", "Compare every number"], ["claims", "Look for proof of the claims"], ["gaps", "Find what it leaves out"], ["check", "Check the quotes"]];

const PATIENCE = "Usually one to two minutes. Google's free AI plan can be slow at busy times.";

export class Working {
  constructor(section) {
    this.section = section;
    this.stage = section.querySelector(".stage");
    this.table = new Table(section.querySelector(".scene"));
    this.steps = section.querySelector("[data-steps]");
    this.wait = section.querySelector("[data-wait]");
    this.problem = section.querySelector("[data-problem]");
    this.title = section.querySelector("[data-working-title]");
    this.again = section.querySelector("[data-again]");
    addEventListener("resize", () => { if (!section.hidden) this.layout(); });
  }

  /** Follow one analysis. Resolves when the report is ready. */
  follow(deck) {
    this.stop();
    this.title.textContent = deck.name;
    this.problem.hidden = this.again.hidden = true;
    this.steps.hidden = false;
    this.wait.textContent = PATIENCE;
    this.steps.innerHTML = STEPS.map(([id, text]) => `<li data-step="${id}">${text}</li>`).join("");
    this.deal(deck);
    return new Promise((resolve, reject) => {
      const source = this.source = new EventSource(`/api/decks/${deck.id}/events`);
      source.onmessage = ({ data }) => {
        const event = JSON.parse(data);
        if (event.type === "page") this.land(event.page);
        if (event.type === "step") this.mark(event);
        if (event.type === "wait") this.wait.textContent = event.message;
        if (event.type === "done") { this.stop(); resolve(); }
        if (event.type === "error") { this.fail(event.message); reject(new Error(event.message)); }
      };
      source.onerror = () => {
        if (source.readyState !== EventSource.CLOSED) return;      // it reconnects by itself
        this.fail("The connection to the server was lost. Is it still running?");
        reject(new Error("lost"));
      };
    });
  }

  stop() {
    this.source?.close();
    clearInterval(this.riffle);
    this.riffling = false;
  }

  fail(message) {
    this.stop();
    this.wait.textContent = "";
    this.problem.textContent = message;
    this.problem.hidden = this.again.hidden = false;
    this.steps.hidden = true;                // what it was doing doesn't matter any more, and the message needs the room
  }

  mark({ step, detail }) {
    const at = STEPS.findIndex(([id]) => id === step);
    [...this.steps.children].forEach((row, i) => {
      row.classList.toggle("past", i < at);
      row.classList.toggle("now", i === at);
    });
    if (at >= 0) this.steps.children[at].textContent = detail;
    this.wait.textContent = PATIENCE;
    if (step !== "read") this.startRiffle();
  }

  deal(deck) {
    this.table.clear();
    this.landed = new Set();
    this.measure(deck.pages.length);
    // The unread slides wait in a pile at the back of the table, big enough to see that something is there.
    const back = -(this.rows / 2 + .3) * this.gapY;
    deck.pages.forEach(({ page }) => {
      const element = document.createElement("div");
      element.innerHTML = `<img src="/api/decks/${deck.id}/pages/${page}/small.webp" alt="" loading="eager" decoding="async">`;
      const pile = onTable(this.gapX * (this.across / 2 - .9), back, 20 + (deck.pages.length - page) * 2.5, 44, 9 + Math.sin(page * 5) * 2);
      const card = this.table.add(element, this.at({ ...pile, s: this.size * 1.5 }));
      card.element.style.zIndex = page;
      card.speed = 7;
    });
  }

  measure(n) {
    this.w = this.stage.clientWidth;
    this.h = this.stage.clientHeight;
    this.phone = stacked.matches;
    const cw = this.phone ? Math.min(this.w * .62, 336) : Math.min(Math.max(this.w * .3, 240), 528);
    const room = this.phone ? this.w * .92 : this.w * .56;
    this.across = Math.max(3, Math.ceil(Math.sqrt(n * (this.phone ? .9 : 1.25))));
    this.gapX = room / this.across;
    this.gapY = this.gapX * .66;
    this.size = (this.gapX * .92) / cw;
    this.rows = Math.ceil(n / this.across);
  }

  at(pose) {
    return { ...pose, x: pose.x + (this.phone ? .5 : .68) * this.w, y: pose.y + (this.phone ? .28 : .5) * this.h };
  }

  slot(i, height = 0) {
    const u = ((i % this.across) - (this.across - 1) / 2) * this.gapX;
    const v = (Math.floor(i / this.across) - (this.rows - 1) / 2) * this.gapY;
    return this.at({ ...onTable(u, v, height, 44, Math.sin(i * 7) * 1.6), s: this.size });
  }

  land(page) {
    const card = this.table.cards[page - 1];
    if (!card || this.landed.has(page)) return;
    this.landed.add(page);
    setTimeout(() => { card.goal = this.slot(page - 1); this.table.wake(); }, calm.matches ? 0 : this.landed.size * 38);
  }

  layout() {
    this.measure(this.table.cards.length);
    this.table.aim((i) => (this.landed.has(i + 1) ? this.slot(i) : null));
  }

  /** A wave runs through the slides, as if someone is leafing through them. */
  startRiffle() {
    if (calm.matches || this.riffling) return;
    this.riffling = true;
    let head = 0;
    const n = this.table.cards.length;
    this.riffle = setInterval(() => {
      if (document.hidden || this.section.hidden) return;
      head = (head + 1) % (n + 8);
      this.table.aim((i) => (this.landed.has(i + 1) ? this.slot(i, Math.max(0, 1 - Math.abs(i - head) / 3) * 70) : null));
    }, 110);
  }
}
