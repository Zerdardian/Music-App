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
