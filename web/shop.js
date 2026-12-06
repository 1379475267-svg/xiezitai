// Preview any day with ?theme=xmas, or turn it off with ?theme=plain.
const XMAS = (() => {
  const q = new URLSearchParams(location.search).get("theme");
  if (q) return q === "xmas";
  const d = new Date(Date.now() + 8 * 3600e3);
  return d.getUTCMonth() === 11 && d.getUTCDate() <= 26;
})();
if (XMAS) {
  document.documentElement.classList.add("xmas");
  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("fav")?.setAttribute("href", "/static/img/icon-xmas.svg");
    document.getElementById("touch-icon")?.setAttribute("href", "/static/img/icon-xmas-180.png");
  });
}
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const SANTA_HAT = `<g><path d="M15.5 6 Q19 -8 33.5 -5.5 L29 6 Z" fill="#E0685A" stroke="#8B5E3C" stroke-width="1.4" stroke-linejoin="round"/>
<rect x="13" y="3.6" width="18" height="4.8" rx="2.4" fill="#fff" stroke="#8B5E3C" stroke-width="1.4"/>
<circle cx="33.5" cy="-5.5" r="2.8" fill="#fff" stroke="#8B5E3C" stroke-width="1.3"/></g>`;
const MASCOT_G = `<g transform="rotate(-18 22 22)">
<rect x="15" y="6" width="14" height="26" rx="7" fill="#F2C46B" stroke="#8B5E3C" stroke-width="1.5"/>
<rect x="15" y="6" width="14" height="6" rx="3" fill="#F6A8A0" stroke="#8B5E3C" stroke-width="1.5"/>
<path d="M15 31 L22 41 L29 31 Z" fill="#F7E3C0" stroke="#8B5E3C" stroke-width="1.5" stroke-linejoin="round"/>
<path d="M20.3 38.5 L22 41 L23.7 38.5 Z" fill="#5A4632"/>
<circle cx="19.5" cy="20" r="1.4" fill="#5A4632"/><circle cx="24.5" cy="20" r="1.4" fill="#5A4632"/>
<path d="M20 23.5 Q22 25.5 24 23.5" fill="none" stroke="#5A4632" stroke-width="1.2" stroke-linecap="round"/>
<circle cx="17.5" cy="23" r="1.3" fill="#F6A8A0"/><circle cx="26.5" cy="23" r="1.3" fill="#F6A8A0"/>${XMAS ? SANTA_HAT : ""}</g>`;
const MASCOT = `<svg class="mascot bob" viewBox="0 0 44 44" aria-hidden="true">${MASCOT_G}</svg>`;
const STAR = `<svg class="star" viewBox="0 0 22 22" aria-hidden="true"><path d="M11 2 L13 8.5 L20 9 L14.5 13 L16.5 20 L11 16 L5.5 20 L7.5 13 L2 9 L9 8.5 Z" fill="#F7E3A1" stroke="#C9A35A" stroke-width="1.2" stroke-linejoin="round"/></svg>`;
// Hand-drawn style doodles for 小抄铺. Any element with data-d="<name>" gets that doodle.
const INK = "#8B5E3C";
const DOODLE = {
  note: `<svg viewBox="0 0 32 32"><rect x="8" y="4" width="18" height="24" rx="3" fill="#FFF6E5" stroke="${INK}" stroke-width="1.5"/>
<path d="M12 11h10M12 15h10M12 19h6" stroke="#E6CFAE" stroke-width="1.5" stroke-linecap="round"/>
<g fill="#fff" stroke="${INK}" stroke-width="1.2"><circle cx="8" cy="9" r="1.8"/><circle cx="8" cy="16" r="1.8"/><circle cx="8" cy="23" r="1.8"/></g>
<path d="M21.5 22.2c-1-.9-2.4-1.9-2.4-3 0-.7.5-1.2 1.2-1.2.5 0 .9.3 1.2.7.3-.4.7-.7 1.2-.7.7 0 1.2.5 1.2 1.2 0 1.1-1.4 2.1-2.4 3z" fill="#F6A8A0"/></svg>`,
  pen: `<svg viewBox="0 0 32 32"><g transform="rotate(35 16 16)"><rect x="12.5" y="3" width="7" height="17" rx="3" fill="#F6CFC4" stroke="${INK}" stroke-width="1.5"/>
<path d="M12.5 20h7l-3.5 8z" fill="#FFF6E5" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/><path d="M16 24.5v3" stroke="${INK}" stroke-width="1.2"/>
<rect x="12.5" y="7" width="7" height="2.5" fill="#F2C46B"/></g><path d="M5 27c2-1.5 3.5 1 5.5-.5" fill="none" stroke="#C08A5B" stroke-width="1.3" stroke-linecap="round"/></svg>`,
  paper: `<svg viewBox="0 0 32 32"><rect x="9" y="7" width="16" height="20" rx="2" fill="#F7E3C0" stroke="${INK}" stroke-width="1.4" transform="rotate(8 17 17)"/>
<path d="M6 5h13l5 5v17H6z" fill="#fff" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/><path d="M19 5v5h5" fill="#F6CFC4" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/>
<path d="M10 15h9M10 19h9M10 23h5" stroke="#E6CFAE" stroke-width="1.5" stroke-linecap="round"/></svg>`,
  house: `<svg viewBox="0 0 32 32"><path d="M7 15v12h18V15" fill="#FFF6E5" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/>
<path d="M4 16 16 5l12 11" fill="#F6A8A0" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>
<rect x="13" y="19" width="6" height="8" rx="3" fill="#F2C46B" stroke="${INK}" stroke-width="1.3"/>
<path d="M16 14.8c-.8-.7-2-1.5-2-2.4 0-.6.4-1 1-1 .4 0 .8.2 1 .6.2-.4.6-.6 1-.6.6 0 1 .4 1 1 0 .9-1.2 1.7-2 2.4z" fill="#fff"/></svg>`,
  chat: `<svg viewBox="0 0 32 32"><path d="M6 7h20a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H14l-6 5v-5H6a3 3 0 0 1-3-3V10a3 3 0 0 1 3-3z" fill="#CFE3D4" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/>
<path d="M16 19.5c-1.3-1.1-3.2-2.4-3.2-4 0-1 .7-1.7 1.6-1.7.7 0 1.2.4 1.6.9.4-.5.9-.9 1.6-.9.9 0 1.6.7 1.6 1.7 0 1.6-1.9 2.9-3.2 4z" fill="#F6A8A0"/></svg>`,
  clip: `<svg viewBox="0 0 20 44"><path d="M13 14v17a4 4 0 0 1-8 0V9a6 6 0 0 1 12 0v22" fill="none" stroke="#B9A58C" stroke-width="2.2" stroke-linecap="round"/></svg>`,
  heart: `<svg viewBox="0 0 32 32"><path d="M16 27C11 23 4 18.5 4 12.3 4 8.8 6.6 6 10 6c2.6 0 4.6 1.5 6 3.6C17.4 7.5 19.4 6 22 6c3.4 0 6 2.8 6 6.3C28 18.5 21 23 16 27z" fill="#F6A8A0" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/>
<path d="M9 11.5c.3-1.4 1.3-2.4 2.6-2.6" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round"/></svg>`,
  sparkle: `<svg viewBox="0 0 32 32"><path d="M16 3c1 7 3 10 13 13-10 3-12 6-13 13-1-7-3-10-13-13 10-3 12-6 13-13z" fill="#F7E3A1" stroke="#C9A35A" stroke-width="1.3" stroke-linejoin="round"/></svg>`,
  snow: `<svg viewBox="0 0 32 32"><g stroke="#AFC6D6" stroke-width="2.2" stroke-linecap="round"><path d="M16 3v26M4.7 9.5l22.6 13M4.7 22.5l22.6-13"/>
<path d="M12.5 5.5 16 8.5l3.5-3M12.5 26.5 16 23.5l3.5 3"/></g></svg>`,
  gift: `<svg viewBox="0 0 32 32"><rect x="5" y="12" width="22" height="16" rx="2" fill="#E0685A" stroke="${INK}" stroke-width="1.5"/>
<rect x="3.5" y="8" width="25" height="6" rx="2" fill="#F08F82" stroke="${INK}" stroke-width="1.5"/><path d="M16 8v20" stroke="#8DB596" stroke-width="4"/>
<path d="M16 8c-3-5-9-4-6 0zM16 8c3-5 9-4 6 0z" fill="#8DB596" stroke="${INK}" stroke-width="1.3" stroke-linejoin="round"/></svg>`,
  cane: `<svg viewBox="0 0 24 40"><path d="M8 38V12a6 6 0 0 1 12 0v3" fill="none" stroke="${INK}" stroke-width="7" stroke-linecap="round"/>
<path d="M8 38V12a6 6 0 0 1 12 0v3" fill="none" stroke="#fff" stroke-width="4.6" stroke-linecap="round"/>
<path d="M8 38V12a6 6 0 0 1 12 0v3" fill="none" stroke="#E0685A" stroke-width="4.6" stroke-linecap="butt" stroke-dasharray="3 3.5"/></svg>`,
  cloud: `<svg viewBox="0 0 56 36"><path d="M14 31a9 9 0 0 1-1-18 12 12 0 0 1 23-3 10 10 0 0 1 9 21z" fill="#fff" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round"/>
<circle cx="23" cy="20" r="1.4" fill="#5A4632"/><circle cx="32" cy="20" r="1.4" fill="#5A4632"/><path d="M25.5 23q2 1.8 4 0" fill="none" stroke="#5A4632" stroke-width="1.2" stroke-linecap="round"/>
<circle cx="20" cy="23" r="1.6" fill="#F6A8A0" opacity=".8"/><circle cx="35" cy="23" r="1.6" fill="#F6A8A0" opacity=".8"/></svg>`,
};

function decorate(root = document) {
  for (const el of root.querySelectorAll("[data-d]")) {
    if (el.firstChild) continue;
    el.innerHTML = DOODLE[el.dataset.d] || "";
    el.setAttribute("aria-hidden", "true");
  }
}


document.addEventListener("DOMContentLoaded", () => {
  const m = document.getElementById("mascot"); if (m) m.outerHTML = MASCOT;
  decorate();
});
