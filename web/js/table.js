// The 3D table. Every slide is a real element moved with CSS transforms, so there is no
// 3D library to load and the text stays sharp. The loop only runs while something moves.

const KEYS = ["x", "y", "z", "rx", "ry", "rz", "s"];
const RAD = Math.PI / 180;
export const calm = matchMedia("(prefers-reduced-motion: reduce)");
/** Words under the cards instead of beside them. The same question as in table.css. */
export const stacked = matchMedia("(max-width: 860px) and (max-aspect-ratio: 1/1)");

/** Put a card on a table tilted by `tilt` degrees: u and v lie on the table, h is the height above it. */
export function onTable(u, v, h, tilt, spin = 0) {
  const cos = Math.cos(tilt * RAD), sin = Math.sin(tilt * RAD);
  return { x: u, y: v * cos - h * sin, z: v * sin + h * cos, rx: tilt, ry: 0, rz: spin, s: 1 };
}

export function blend(a, b, t) {
  const out = {};
  for (const k of KEYS) out[k] = a[k] + (b[k] - a[k]) * t;
  return out;
}

export const ease = (t) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));

export class Table {
  constructor(root) {
    this.root = root;
    this.cards = [];
    this.frame = 0;
    this.last = 0;
    this.eye = { x: 0, y: 0, toX: 0, toY: 0 };
    this.step = this.step.bind(this);
  }

  add(element, pose) {
    element.classList.add("card");
    this.root.append(element);
    const card = { element, now: { ...pose }, goal: { ...pose }, speed: 9 };
    this.cards.push(card);
    this.paint(card);
    return card;
  }

  clear() {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    this.cards = [];
    this.root.replaceChildren();
  }

  /** Give every card a new goal. pose(i, count) returns where card i should go. */
  aim(pose) {
    this.cards.forEach((card, i) => { card.goal = pose(i, this.cards.length, card) || card.goal; });
    this.wake();
  }

  /** Move the viewer's eye a little with the mouse, so you can see the depth. x and y run from -1 to 1. */
  look(x, y) {
    if (calm.matches) return;
    this.eye.toX = x;
    this.eye.toY = y;
    this.wake();
  }

  wake() {
    if (calm.matches) {
      for (const card of this.cards) { card.now = { ...card.goal }; this.paint(card); }
      return;
    }
    if (!this.frame) {
      this.last = performance.now();
      this.frame = requestAnimationFrame(this.step);
    }
  }

  step(time) {
    const dt = Math.min((time - this.last) / 1000, .05);
    this.last = time;
    let moving = false;
    const { eye } = this;
    if (Math.abs(eye.toX - eye.x) + Math.abs(eye.toY - eye.y) > .004) {
      const pull = 1 - Math.exp(-dt * 5);
      eye.x += (eye.toX - eye.x) * pull;
      eye.y += (eye.toY - eye.y) * pull;
      this.root.style.perspectiveOrigin = `${(62 + eye.x * 14).toFixed(2)}% ${(34 + eye.y * 12).toFixed(2)}%`;
      moving = true;
    }
    for (const card of this.cards) {
      const pull = 1 - Math.exp(-dt * card.speed);
      let off = 0;
      for (const k of KEYS) {
        const gap = card.goal[k] - card.now[k];
        off = Math.max(off, Math.abs(gap) * (k === "s" ? 400 : 1));
        card.now[k] += gap * pull;
      }
      if (off > .05) { moving = true; this.paint(card); }
    }
    this.frame = moving ? requestAnimationFrame(this.step) : 0;
  }

  paint({ element, now: p }) {
    element.style.transform = `translate3d(${p.x.toFixed(2)}px,${p.y.toFixed(2)}px,${p.z.toFixed(2)}px) ` +
      `rotateX(${p.rx.toFixed(2)}deg) rotateY(${p.ry.toFixed(2)}deg) rotateZ(${p.rz.toFixed(2)}deg) scale(${p.s.toFixed(3)})`;
  }
}
