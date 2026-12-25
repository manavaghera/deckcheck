// The opening page: one deck of cards that moves through five scenes as you scroll.
import { Table, blend, calm, ease, onTable, stacked } from "./table.js";

const bars = (...h) => `<svg viewBox="0 0 160 70" preserveAspectRatio="none">${h.map((v, i) =>
  `<rect x="${i * (160 / h.length) + 3}" y="${70 - v}" width="${160 / h.length - 8}" height="${v}" fill="${i === h.length - 1 ? "#1a6b4b" : "#c3d3ca"}"/>`).join("")}</svg>`;
const rows = (...w) => `<svg viewBox="0 0 160 74" preserveAspectRatio="none">${w.map((v, i) =>
  `<rect x="0" y="${i * 15 + 2}" width="${v}" height="${i ? 6 : 10}" fill="${i ? "#c3d3ca" : "#0e1f18"}"/>`).join("")}</svg>`;
const line = `<svg viewBox="0 0 160 74"><path d="M2 70h156M2 70V4" stroke="#c3d3ca" stroke-width="2" fill="none"/><path d="M6 64l28-8 28-4 28-15 28-10 32-22" stroke="#1a6b4b" stroke-width="5" fill="none"/></svg>`;
const people = `<svg viewBox="0 0 160 74">${[0, 1, 2, 3].map((i) =>
  `<circle cx="${22 + i * 38}" cy="24" r="13" fill="#c3d3ca"/><rect x="${8 + i * 38}" y="44" width="28" height="6" fill="#0e1f18"/><rect x="${12 + i * 38}" y="55" width="20" height="4" fill="#c3d3ca"/>`).join("")}</svg>`;
const rings = `<svg viewBox="0 0 160 74"><circle cx="38" cy="37" r="34" fill="#dfe9e3"/><circle cx="38" cy="46" r="24" fill="#a9d3bf"/><circle cx="38" cy="56" r="13" fill="#1a6b4b"/><path d="M90 14h64M90 37h50M90 60h38" stroke="#c3d3ca" stroke-width="7"/></svg>`;

const flag = (at, color, more = "") => `<i class="flag ${more}" style="--at:${at}%;--flag:var(--${color})"></i>`;

const low = (at, color) => flag(at, color, "low");

// Bottom card first. The three with words are real lines from SEOmoz's 2011 deck.
const CARDS = [
  { html: people }, { html: bars(18, 26, 38, 52, 66) }, { html: rows(92, 150, 138, 146, 90), flags: low(16, "yellow") }, { html: rings },
  { html: line }, { html: rows(70, 120, 150, 110, 132), flags: low(66, "blue") }, { html: bars(60, 44, 52, 30, 24, 40) },
  { id: "metrics", on: 3, no: 20, flags: flag(30, "blue"), html: `<dl>
      <div><dt><mark>Current Revenue Run Rate (June)</mark></dt><dd>~$10.8 million</dd></div>
      <div><dt><mark>Number of PRO Subscribers</mark></dt><dd>~13,500</dd></div>
      <div><dt><mark>Avg. Monthly Revenue / Subscriber</mark></dt><dd>~$93</dd></div></dl>` },
  { html: people, flags: low(38, "red") },
  { id: "later", on: 2, no: 21, flags: flag(56, "red"), html: `<strong><mark>~82%</mark></strong><em>Gross Margins</em>` },
  { html: rows(110, 140, 96, 150, 120) }, { html: bars(12, 20, 34, 58), flags: low(80, "yellow") },
  { id: "early", on: 2, no: 3, flags: flag(16, "red"), html: `<strong>we maintain margins of <mark>83%+</mark></strong>` },
  { html: rings }, { html: line },
  { html: `<strong>The pitch deck</strong><em>Every number in it is a claim.</em>` },
];

export class Story {
  constructor(section) {
    this.section = section;
    this.track = section.querySelector(".track");
    this.stage = section.querySelector(".stage");
    this.captions = [...section.querySelectorAll(".caption")];
    this.table = new Table(section.querySelector(".scene"));
    this.scene = -1;
    this.dealt = false;
    this.running = false;
    this.onScroll = () => this.update();
    this.onPointer = (e) => this.table.look((e.clientX / this.w - .5) * 2, (e.clientY / this.h - .5) * 2);
    this.onResize = () => { this.measure(); this.update(); };
    // The words can grow after the first look: links and messages appear later. The cards make room.
    this.words = new ResizeObserver(() => { if (this.running) this.onResize(); });
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.measure();
    if (!this.table.cards.length) this.deal();
    addEventListener("scroll", this.onScroll, { passive: true });
    addEventListener("resize", this.onResize);
    if (matchMedia("(hover: hover)").matches) addEventListener("pointermove", this.onPointer, { passive: true });
    this.captions.forEach((caption) => this.words.observe(caption));
    this.update();
  }

  stop() {
    this.running = false;
    this.words.disconnect();
    removeEventListener("scroll", this.onScroll);
    removeEventListener("resize", this.onResize);
    removeEventListener("pointermove", this.onPointer);
  }

  measure() {
    this.w = this.stage.clientWidth;
    this.h = this.stage.clientHeight;
    this.phone = stacked.matches;
    this.cw = this.phone ? Math.min(this.w * .62, 336) : Math.min(Math.max(this.w * .3, 240), 528);
    // Where the deck sits: right of the words, or on a phone in the middle of the room the words leave above them.
    this.cx = this.phone ? this.w * .5 : this.w * .7;
    this.places = this.captions.map((caption) => {
      if (!this.phone) return { cy: this.h * .53, size: 1 };
      const bar = 68, room = Math.max(90, caption.offsetTop - bar);
      return { cy: bar + room * .5, size: Math.min(1, room / (this.cw * 1.02)) };
    });
  }

  deal() {
    CARDS.forEach((spec, i) => {
      const element = document.createElement("div");
      if (spec.on) element.className = `on-${spec.on}`;
      element.innerHTML = `<div class="face">${spec.html}</div>${spec.no ? `<span class="no">${spec.no}</span>` : ""}${spec.flags || ""}`;
      const from = this.at(onTable(this.w * .55, -this.h * 1.1, 260 + i * 14, 52, -120));
      const card = this.table.add(element, calm.matches ? this.poses(0, i) : from);
      card.speed = 5.5;
    });
    if (calm.matches) { this.dealt = true; return; }
    // One opening moment: the slides are dealt on to the table one after another.
    this.table.cards.forEach((card, i) => setTimeout(() => {
      if (this.progress() < .15) { card.goal = this.poses(0, i); this.table.wake(); }
      if (i === CARDS.length - 1) setTimeout(() => {
        this.dealt = true;
        this.table.cards.forEach((c) => { c.speed = 10; });
        this.update();
      }, 420);
    }, 60 + i * 48));
  }

  /** From the middle of the table to a place on the screen, smaller if the scene has little room. */
  at(pose, scene = 0) {
    const { cy, size } = this.places[scene];
    return { ...pose, x: pose.x * size + this.cx, y: pose.y * size + cy, z: pose.z * size, s: pose.s * size };
  }

  /** Where card i sits in each of the five scenes. */
  poses(scene, i) {
    const { cw, phone } = this, n = CARDS.length, id = CARDS[i].id;
    const wobble = Math.sin(i * 12.9898) * 43758.5453, r = (wobble - Math.floor(wobble)) - .5;
    const stack = (tilt, spin, gap, s = 1) => this.at({ ...onTable(r * 5, -r * 7 + cw * .02, (i - n / 2) * gap, tilt, spin + r * 2.2), s }, scene);
    if (scene === 0) return stack(54, -34, phone ? 5 : 9, phone ? 1 : 1.12);
    if (scene === 1) {
      // The deck laid out flat. The pieces the search picked are lifted off the table.
      const across = 4, gapX = cw * (phone ? .38 : .47), gapY = cw * (phone ? .33 : .37);
      const pose = onTable(((i % across) - (phone ? 1.5 : 1.68)) * gapX, (Math.floor(i / across) - 1.5) * gapY, id ? cw * .26 : i * .5, 40, r * 5);
      return this.at({ ...pose, s: (phone ? .36 : .44) * (id ? (phone ? 1.15 : 1.32) : 1) }, scene);
    }
    // Scenes 2 and 3: the deck waits on the table while the slides that matter are held up.
    const waiting = () => {
      const pose = this.at(onTable(r * 8 + cw * .1, cw * .55, (i - n) * 3, 66, -22 + r * 3), scene);
      return { ...pose, y: pose.y + cw * (phone ? .16 : .3), z: pose.z - 480 };
    };
    if (scene === 2) {
      const k = phone ? .92 : 1.04;
      if (id === "early") return this.at({ x: -cw * .16, y: -cw * .34, z: 40, rx: 4, ry: 11, rz: -2.5, s: k }, scene);
      if (id === "later") return this.at({ x: cw * .16, y: cw * .2, z: 130, rx: 2, ry: -9, rz: 1.5, s: k }, scene);
      return waiting();
    }
    if (scene === 3) {
      if (id === "metrics") return this.at({ x: 0, y: -cw * .06, z: 150, rx: 5, ry: -13, rz: 1, s: phone ? 1.1 : 1.28 }, scene);
      return waiting();
    }
    return stack(62, 24, phone ? 7 : 12);
  }

  progress() {
    const room = this.track.offsetHeight - this.h;
    return room > 0 ? Math.min(1, Math.max(0, (scrollY - this.track.offsetTop) / room)) : 0;
  }

  update() {
    if (!this.running) return;
    const scenes = this.captions.length - 1;
    const place = this.progress() * scenes;
    const base = Math.min(Math.floor(place), scenes - 1);
    // Each scene holds still for a while, then hands over to the next.
    const hand = calm.matches ? Math.round(place - base) : (place - base - .3) / .55;
    if (this.dealt || place > .15) {
      this.dealt = true;
      this.table.aim((i, n) => {
        const late = (i / n) * .28;
        return blend(this.poses(base, i), this.poses(base + 1, i), ease((hand - late) / (1 - .28)));
      });
    }
    const near = Math.round(base + Math.min(1, Math.max(0, hand)));
    this.captions.forEach((caption, i) => {
      const away = base + Math.min(1, Math.max(0, hand)) - i;
      const show = Math.max(0, 1 - Math.abs(away) * 2.4);
      caption.style.setProperty("--show", show.toFixed(3));
      caption.style.setProperty("--shift", `${(-away * 70).toFixed(1)}px`);
      if (caption.inert === (i === near)) caption.inert = i !== near;
      caption.classList.toggle("live", i === near);
    });
    if (near !== this.scene) this.stage.dataset.scene = this.scene = near;
  }
}
