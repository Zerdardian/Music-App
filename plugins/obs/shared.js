// What several pages have, see shared.css: a station board, and a cassette.
"use strict";

function half(name, text) {
  const one = document.createElement("b"), inside = document.createElement("i");
  one.className = name;
  inside.textContent = text;
  one.append(inside);
  return one;
}

// Rows of letters that turn over when they change.
class Board {
  constructor(box) { this.box = box; this.clear(); }

  clear() { this.shape = null; this.rows = []; this.box.replaceChildren(); }

  // rows: [{ lit, parts: [{ name (its class), size (how many letters; without: plain text), text }] }]
  set(rows, moving) {
    const shape = rows.map(row => row.parts.map(part => part.name + (part.size || "")).join()).join("|");
    if (shape !== this.shape) { this.build(rows); this.shape = shape; }
    rows.forEach((row, i) => {
      const mine = this.rows[i];
      mine.box.classList.toggle("new", !!row.lit);
      row.parts.forEach((part, p) => {
        const { box, cells, now } = mine.parts[p];
        if (!part.size) { if (box.textContent !== part.text) box.textContent = part.text; return; }
        let text = Array.from(String(part.text || "").toUpperCase());
        if (text.length > part.size) text = [...text.slice(0, part.size - 1), "…"];
        cells.forEach((cell, n) => {
          const fresh = text[n] || " ", was = now[n];
          if (fresh === was) return;
          now[n] = fresh;
          cell.classList.toggle("wide", fresh.codePointAt(0) > 0x2e7f);
          if (moving) this.turn(cell, was, fresh, i * 90 + n * 22); else cell.replaceChildren(half("top", fresh), half("low", fresh));
        });
      });
    });
  }

  build(rows) {
    this.rows = rows.map(row => {
      const box = document.createElement("div");
      box.className = "row";
      const parts = row.parts.map(part => {
        const span = document.createElement("span"), cells = Array.from({ length: part.size || 0 }, () => document.createElement("div"));
        span.className = part.name;
        for (const cell of cells) { cell.className = "cell"; cell.append(half("top", " "), half("low", " ")); }
        span.append(...cells);
        box.append(span);
        return { box: span, cells, now: cells.map(() => " ") };
      });
      return { box, parts };
    });
    this.box.replaceChildren(...this.rows.map(row => row.box));
  }

  turn(cell, was, text, wait) {
    const top = half("top", was), low = half("low", text);
    cell.replaceChildren(half("top", text), half("low", was), top, low);
    top.animate([{ transform: "rotateX(0)" }, { transform: "rotateX(-90deg)" }], { duration: 130, delay: wait, easing: "ease-in", fill: "both" });
    low.animate([{ transform: "rotateX(90deg)" }, { transform: "rotateX(0)" }], { duration: 130, delay: wait + 130, easing: "ease-out", fill: "both" })
      .onfinish = () => { if (low.isConnected) cell.replaceChildren(half("top", text), half("low", text)); };
  }
}

class Cassette {
  constructor(box) {
    this.box = box;
    const spokes = [0, 60, 120, 180, 240, 300].map(a => `<rect x="-2" y="-13" width="4" height="6" fill="#2a1f1a" transform="rotate(${a})"/>`).join("");
    const reel = x => `<g transform="translate(${x} 62)"><circle class="wound" fill="#2a1f1a"/><g class="turn"><circle r="13" fill="#f3ead8"/>${spokes}</g></g>`;
    box.classList.add("tape");
    box.innerHTML = `<svg viewBox="0 0 262 166"><rect width="262" height="166" rx="11" fill="#33363f"/><rect class="sheet" x="13" y="11" width="236" height="112" rx="6"/>
      <rect class="one" x="13" y="87" width="236" height="22"/><path class="two" d="M13 109H249V119a4 4 0 0 1-4 4H17a4 4 0 0 1-4-4Z"/><path d="M24 36H238" stroke="#9db4d6"/>
      <rect x="56" y="41" width="150" height="42" rx="21" fill="#1c1e24"/><rect x="106" y="46" width="50" height="32" fill="#5a4636"/>${reel(82)}${reel(180)}
      <path d="M58 166L68 134H194L204 166Z" fill="#26282f"/><circle cx="92" cy="152" r="5" fill="#111"/><circle cx="170" cy="152" r="5" fill="#111"/></svg>
      <div class="ink"><div class="named line"><span></span></div><div class="by"></div></div><div class="stripe"><div class="for"></div><div class="hearts"></div></div>`;
    this.far(0);
  }

  set(texts) {                         // { named, by, for, hearts }
    let other = false;
    for (const [name, text] of Object.entries(texts)) {
      const one = this.box.querySelector("." + name), box = one.firstElementChild || one;
      if (box.textContent !== text) { box.textContent = text; other = true; }
    }
    return other;
  }

  far(part) {                          // how far the song is, from 0 to 1
    const size = whole => Math.sqrt(182 + whole * 220).toFixed(2), [left, right] = this.box.querySelectorAll(".wound");
    left.setAttribute("r", size(1 - part));
    right.setAttribute("r", size(part));
  }
}

// Moving bars: how loud each part of the music is, measured by the player (the server's /levels, see plugin.py).
// box: an element with the class "bars"; it gets a canvas. Its colour is the CSS variable --bars (else --accent).
// set(look): { look: bars | mirrored | wave | ring, count, motion: lively | smooth | calm, fall } or null (off).
// A source with them shows them with show(true), and they stop being measured for it with show(false).
class Bars {
  constructor(box) {
    this.box = box;
    this.canvas = document.createElement("canvas");
    box.append(this.canvas);
    this.look = null; this.shown = false; this.source = null;
    this.target = new Array(48).fill(0); this.now = new Array(48).fill(0); this.got = 0;
    this.draw = this.draw.bind(this);
    requestAnimationFrame(this.draw);
  }

  set(look) {
    this.look = look && look.look ? look : null;
    this.box.hidden = !this.look;
    for (const name of ["bars", "mirrored", "wave", "ring"]) this.box.classList.toggle("bars-" + name, !!this.look && this.look.look === name);
    this.listen();
  }

  show(shown) { this.shown = shown; this.listen(); }

  listen() {
    const wanted = !!this.look && this.shown;
    if (wanted && !this.source) {
      this.source = new EventSource("/levels");
      this.source.onmessage = e => {
        try { const levels = JSON.parse(e.data); if (Array.isArray(levels)) { this.target = levels; this.got = performance.now(); } } catch {}
      };
    } else if (!wanted && this.source) { this.source.close(); this.source = null; }
  }

  levels(count) {
    // The 48 measured parts over `count` bars: each bar the loudest of its parts.
    const stale = performance.now() - this.got > 400, fall = !this.look || this.look.fall !== false;
    const target = stale && fall ? null : this.target;
    const up = { lively: .7, smooth: .4, calm: .2 }[this.look && this.look.motion] || .4;
    const out = [];
    for (let i = 0; i < count; i++) {
      const a = Math.floor(i * 48 / count), b = Math.max(a + 1, Math.floor((i + 1) * 48 / count));
      let most = 0;
      if (target) for (let j = a; j < b; j++) most = Math.max(most, target[j] || 0);
      const was = this.now[i] || 0;
      this.now[i] = was + (most - was) * (most > was ? up : up * .45);
      out.push(this.now[i]);
    }
    return out;
  }

  draw() {
    requestAnimationFrame(this.draw);
    const c = this.canvas, box = this.box;
    if (!this.look || !box.offsetWidth) return;
    const ratio = devicePixelRatio || 1, w = box.clientWidth, h = box.clientHeight;
    if (c.width !== Math.round(w * ratio) || c.height !== Math.round(h * ratio)) { c.width = Math.round(w * ratio); c.height = Math.round(h * ratio); }
    const g = c.getContext("2d");
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, w, h);
    const style = getComputedStyle(box), color = (style.getPropertyValue("--bars") || style.getPropertyValue("--accent") || "#1db954").trim();
    const look = this.look.look, count = Math.max(4, Math.min(64, this.look.count || 24));
    const levels = this.levels(look === "ring" ? Math.max(count, 32) : count);
    g.fillStyle = color; g.strokeStyle = color;
    if (look === "ring") {
      const n = levels.length, mid = [w / 2, h / 2], inner = Math.min(w, h) * .345, outer = Math.min(w, h) * .5, width = Math.max(2, inner * 2 * Math.PI / n * .45);
      g.lineCap = "round"; g.lineWidth = width;
      levels.forEach((v, i) => {
        const a = i / n * Math.PI * 2 - Math.PI / 2, from = inner + width, to = from + Math.max(.04, v) * (outer - from - width / 2);
        g.beginPath(); g.moveTo(mid[0] + Math.cos(a) * from, mid[1] + Math.sin(a) * from); g.lineTo(mid[0] + Math.cos(a) * to, mid[1] + Math.sin(a) * to); g.stroke();
      });
      return;
    }
    if (look === "wave") {
      g.lineWidth = Math.max(2, h * .07); g.lineCap = g.lineJoin = "round";
      const pad = g.lineWidth, points = levels.map((v, i) => [pad + i / (levels.length - 1) * (w - 2 * pad), h - pad - v * (h - 2 * pad)]);
      g.beginPath(); g.moveTo(...points[0]);
      for (let i = 1; i < points.length; i++) {
        const [x0, y0] = points[i - 1], [x1, y1] = points[i];
        g.quadraticCurveTo(x0, y0, (x0 + x1) / 2, (y0 + y1) / 2);
      }
      g.lineTo(...points[points.length - 1]); g.stroke();
      return;
    }
    const step = w / count, bar = step * .72, round = Math.min(bar / 2, 4);
    const top = (style.getPropertyValue("--bars-top") || "").trim();
    if (top) {          // (a second colour: from it at the top to the first one at the bottom)
      const fill = g.createLinearGradient(0, 0, 0, h);
      fill.addColorStop(0, top); fill.addColorStop(1, color);
      g.fillStyle = fill;
    }
    levels.forEach((v, i) => {
      if (look === "mirrored" && v < .02) return;         // (mirrored: nothing at rest)
      const x = i * step + (step - bar) / 2, size = Math.max(2, v * h);
      const y = look === "mirrored" ? (h - size) / 2 : h - size;
      g.beginPath();
      if (g.roundRect) g.roundRect(x, y, bar, size, round); else g.rect(x, y, bar, size);
      g.fill();
    });
  }
}
