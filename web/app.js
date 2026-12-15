const $ = (id) => document.getElementById(id);
const FIELDS = ["width", "height", "left", "right", "top", "bottom", "pitch", "size", "indent", "gap"];
const SAVE_KEY = "xiezitai-form";
let MODE = "text";
let page = 1, pages = 1, seed = Math.floor(Math.random() * 1e6), presetList = [], st = {};

let MID = localStorage.getItem("xzt-machine") || "";   // which machine the right-hand panel is driving
async function api(path, body) {
  const h = { "X-Machine": MID };
  const res = await fetch(path, body === undefined ? { headers: h } : { method: "POST", headers: { ...h, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "操作失败");
  return data;
}
function toast(msg, bad) {
  const t = $("toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), bad ? 5000 : 2200);
}
const run = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message, true); } };

// ---------------------------------------------------------------- form
function job() {
  const j = { text: $("text").value, mode: MODE, hand: Number($("hand").value), mess: Number($("mess").value), seed, page, font_zh: $("font_zh").value, font_en: $("font_en").value, font_de: $("font_de").value, font_ja: $("font_ja").value, font_ko: $("font_ko").value, font_ru: $("font_ru").value };
  for (const f of FIELDS) j[f] = Number($(f).value);
  return j;
}
function saveForm() {
  const j = job(); delete j.page;
  localStorage.setItem(SAVE_KEY, JSON.stringify({ ...j, preset: $("preset").value }));
}
function fill(p) {
  for (const f of FIELDS) if (p[f] !== undefined) $(f).value = p[f];
  if (Number($("size").value) > 20 || Number($("size").value) < 3) $("size").value = 6.2;
  showLines(); showSize(); showGap();
}

async function loadPresets() {
  presetList = await api("/api/presets");
  $("preset").innerHTML = presetList.map((p, i) => `<option value="${i}">${p.name}</option>`).join("") + `<option value="custom">自定义</option>`;
}
$("preset").onchange = () => {
  const p = presetList[$("preset").value];
  if (p) { fill({ indent: 2, gap: 0, ...p }); refresh(); }
};
$("save-preset").onclick = run(async () => {
  const name = prompt("给这种纸起个名字（比如：学校实验报告纸）");
  if (!name) return;
  const p = { name }; for (const f of FIELDS) p[f] = Number($(f).value);
  presetList = presetList.filter((x) => x.name !== name).concat(p);
  await api("/api/presets", presetList);
  await loadPresets(); $("preset").value = presetList.length - 1; toast("已保存预设");
});

// ---------------------------------------------------------------- preview
let timer = 0, busy = false, again = false;
function refresh() { clearTimeout(timer); timer = setTimeout(draw, 350); saveForm(); }
async function draw() {
  if (busy) { again = true; return; }
  busy = true;
  try {
    $("count").textContent = `${$("text").value.replace(/【(?:居中|右对齐|缩进\d+)】/g, "").replace(/\s+/g, "").length} 字`;
    if (!$("text").value.trim()) { $("paper").innerHTML = ""; $("stats").textContent = ""; return; }
    const req = Math.random().toString(36).slice(2, 12);
    const bar = $("pv-progress");
    const show = setTimeout(() => { bar.hidden = false; }, 400);
    const tick = setInterval(async () => {
      try {
        const p = await (await fetch(`/api/preview-progress?req=${req}`)).json();
        const pct = Math.min(100, Math.round((p.done / p.total) * 100));
        $("pv-bar").style.width = pct + "%";
        $("pv-text").textContent = `正在生成预览 ${pct}%（第一次遇到的字要现算，之后会记住）`;
      } catch (e) { /* ignore */ }
    }, 300);
    let r;
    try { r = await api("/api/preview", { ...job(), req }); }
    finally { clearTimeout(show); clearInterval(tick); bar.hidden = true; $("pv-bar").style.width = "0"; }
    pages = r.pages; page = r.page;
    $("paper").innerHTML = r.svg; if (typeof markSel === "function") markSel();
    $("page-label").textContent = `第 ${page} / ${pages} 页`;
    $("stats").textContent = `本页 ${r.chars} 字 · ${r.stats}` + (r.missing ? ` · 这个字体缺「${r.missing}」，已用文楷补上` : "");
  } catch (e) { toast(e.message, true); }
  finally { busy = false; if (again) { again = false; draw(); } }
}
$("prev").onclick = () => { if (page > 1) { page--; draw(); } };
$("next").onclick = () => { if (page < pages) { page++; draw(); } };
$("reseed").onclick = () => { seed = Math.floor(Math.random() * 1e6); draw(); };
const FONT_IDS = ["font_zh", "font_en", "font_de", "font_ja", "font_ko", "font_ru"];
for (const id of FONT_IDS) $(id).addEventListener("change", () => { saveForm(); draw(); });
// Size, line spacing and lines per page depend on each other. Rule: line spacing >= 1.45 x character size, so
// lines never touch. Whichever one the user just changed wins; the others are worked out here.
const RATIO = 1.45, MIN_RATIO = 1.2;   // auto spacing / tightest spacing allowed for a given character size
const usableH = () => Number($("height").value) - Number($("top").value) - Number($("bottom").value);
const r1 = (v) => Math.round(v * 10) / 10;
function showLines() {
  const pt = Number($("pitch").value);
  $("lines").value = pt > 0 ? Math.floor(usableH() / pt + 1e-6) + 1 : "";
  const r = $("pitch-r"); r.min = r1(Number($("size").value) * MIN_RATIO + 0.04);   // can't go tighter than the characters allow
  r.value = pt; $("pitch-o").textContent = pt.toFixed(1);
}
function showGap() { const v = Number($("gap").value) || 0; $("gap").value = v; $("gap-o").textContent = v.toFixed(1); }
function showSize() { const v = Number($("size").value) || 6; $("size-r").value = v; $("size-o").textContent = v.toFixed(1); }
function note(t) { $("size-note").textContent = t; }
function onSize(v, fromSlider) {                       // user picked a character size
  const sz = Math.min(20, Math.max(3, r1(v || 6)));
  $("size").value = sz; showSize();
  if (Number($("pitch").value) < sz * MIN_RATIO) {
    $("pitch").value = Math.round(sz * RATIO * 100) / 100; showLines();
    note(`字 ${sz} mm 要留出行距 ${$("pitch").value} mm，这一页现在排 ${$("lines").value} 行。`);
  } else { showLines(); note(""); }
}
function fitSize(why) {                                // line spacing was set by the user: shrink the characters if they don't fit
  const pt = Number($("pitch").value), sz = Number($("size").value);
  if (sz * MIN_RATIO > pt) {
    const fit = Math.max(3, Math.floor((pt / MIN_RATIO) * 10) / 10);
    $("size").value = fit; showSize();
    note(`${why}行距只有 ${pt} mm，字大小自动缩到 ${fit} mm，免得上下两行叠在一起。`);
  } else note("");
}
$("gap").addEventListener("input", showGap);
$("size-r").addEventListener("input", () => { onSize(Number($("size-r").value), true); $("preset").value = "custom"; refresh(); });
$("size").addEventListener("input", () => { if (Number($("size").value) >= 3) onSize(Number($("size").value)); });
$("lines").addEventListener("input", () => {
  const n = Math.round(Number($("lines").value));
  if (n < 2) return;
  const pt = Math.round((usableH() / (n - 1)) * 100) / 100;
  if (pt <= 0) return;
  $("pitch").value = pt; $("preset").value = "custom";
  fitSize(`一页 ${n} 行，`); refresh();
});
$("pitch").addEventListener("input", () => { showLines(); fitSize(""); });
$("pitch-r").addEventListener("input", () => {
  $("pitch").value = Math.round(Number($("pitch-r").value) * 10) / 10; $("preset").value = "custom";
  showLines(); note(""); refresh();
});
for (const id of ["height", "top", "bottom"]) $(id).addEventListener("input", showLines);

for (const id of ["text", "hand", "mess", ...FIELDS]) $(id).addEventListener("input", () => { if (id !== "text" && id !== "hand" && id !== "mess") $("preset").value = "custom"; page = id === "text" ? page : page; refresh(); });

// ---------------------------------------------------------------- machine
async function loadPorts() {
  const list = await api("/api/ports");
  const pick = list.find((p) => p.likely) || list[0];
  $("port").innerHTML = list.map((p) => `<option value="${p.port}" ${pick && p.port === pick.port ? "selected" : ""}>${p.port} · ${p.name}</option>`).join("") || `<option value="">没找到串口</option>`;
}
$("connect").onclick = run(async () => {
  if (st.connected) { await api("/api/disconnect", {}); toast("已断开"); }
  else { $("connect").disabled = true; try { await api("/api/connect", { port: $("port").value }); toast("已连接"); } finally { $("connect").disabled = false; } }
  poll();
});
async function jog(dx, dy) {
  const s = Number($("step").value);
  await api("/api/jog", { right: dx * s, down: dy * s });
}
document.querySelectorAll("[data-jog]").forEach((b) => (b.onclick = run(() => jog(...b.dataset.jog.split(",").map(Number)))));
document.addEventListener("keydown", (e) => {
  if (e.target.matches("textarea, input, select") || !st.connected) return;
  const k = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[e.key];
  if (k) { e.preventDefault(); run(() => jog(...k))(); }
  const z = { PageUp: -1, PageDown: 1 }[e.key];
  if (z) { e.preventDefault(); run(() => zjog(z))(); }
});
const zjog = (dir) => api("/api/zjog", { down: dir * Number($("zstep").value) });
document.querySelectorAll("[data-z]").forEach((b) => (b.onclick = run(() => zjog(Number(b.dataset.z)))));
$("touch").onclick = run(async () => {
  const r = await api("/api/touch", {});
  $("touch-info").textContent = `记住了：纸面在 Z${r.touch}，落笔 Z${r.z_down}（多压 ${r.press}），抬笔 Z${r.z_up}。`;
  await loadMachine(); toast("笔高已记住");
});
$("pen-down").onclick = run(() => api("/api/pen", { down: true }));
$("pen-up").onclick = run(() => api("/api/pen", { down: false }));

$("write").onclick = run(async () => {
  if (!confirm(`开始写第 ${page} 页？\n\n请确认笔尖已经对准纸上的起点（预览里的红点），笔是抬起的。`)) return;
  await api("/api/write", job()); toast("开始写了"); poll();
});
$("pause").onclick = run(async () => { await api("/api/pause", {}); poll(); });
$("resume").onclick = run(async () => { await api("/api/resume", {}); poll(); });
$("stop").onclick = run(async () => {
  if (!confirm("停止这一页？笔会抬起，已经写的部分不会撤回。")) return;
  await api("/api/stop", {}); toast("已停止"); poll();
});

const SPEED_WARN = 4000, SPEED_BAD = 8000;
function speedLabel() {
  const v = Number($("speed").value);
  const level = v > SPEED_BAD ? "bad" : v > SPEED_WARN ? "warn" : "ok";
  $("speed-info").className = "hint speed-" + level;
  $("speed-info").textContent = `书写速度 ${v} 毫米/分钟` + {
    ok: v < 2000 ? " · 很慢，墨色最深" : " · 合适",
    warn: ` · 超过 ${SPEED_WARN}，字可能变浅`,
    bad: ` · 超过 ${SPEED_BAD}：笔画太短加速不起来，几乎不会更快，字会更浅`,
  }[level];
}
$("speed").addEventListener("input", speedLabel);
$("speed").addEventListener("change", run(async () => {
  await api("/api/machine", { draw_feed: Number($("speed").value) });
  toast(st.job && ["running", "paused"].includes(st.job.state) ? "已保存，下一页开始生效" : "书写速度已保存");
  draw();
}));

let MACH = null;
async function loadMachine() {
  const m = await api("/api/machine");
  MACH = m;
  document.querySelectorAll("[data-m]").forEach((i) => (i.value = m[i.dataset.m]));
  speedLabel(); renderForce();
}
$("save-machine").onclick = run(async () => {
  const v = {}; document.querySelectorAll("[data-m]").forEach((i) => (v[i.dataset.m] = Number(i.value)));
  await api("/api/machine", v); toast("参数已保存"); draw();
});

async function readAcc() {
  const g = await api("/api/grbl");
  $("acc-xy").value = Math.min(g.$120, g.$121); $("acc-z").value = g.$122;
  $("acc-info").textContent = `机器里现在：X ${g.$120} · Y ${g.$121} · Z ${g.$122} mm/s²，最高速度 ${g.$110}/${g.$111}/${g.$112} mm/min`;
}
$("read-acc").onclick = run(readAcc);
$("save-acc").onclick = run(async () => {
  const xy = Number($("acc-xy").value), z = Number($("acc-z").value);
  if (!confirm(`把机器加速度写成：平面 ${xy}、抬落笔 ${z} mm/s²？
第一次修改前的原值会备份在 grbl-backup.json。`)) return;
  await api("/api/grbl", { $120: xy, $121: xy, $122: z });
  await readAcc(); toast("已写入机器"); draw();
});

let profiles = [];
async function loadProfiles(selected) {
  profiles = await api("/api/profiles");
  $("profile").innerHTML = profiles.length
    ? profiles.map((p) => `<option>${p.name}</option>`).join("")
    : `<option value="">（还没有存过模式）</option>`;
  if (selected) $("profile").value = selected;
  const p = profiles.find((x) => x.name === $("profile").value);
  $("profile-info").textContent = p
    ? `「${p.name}」：书写 ${p.draw_feed} · 空走 ${p.travel_feed} · 下压 ${p.press} · 抬笔 ${p.lift} 毫米 · 曲线精度 ${p.tolerance} · 加速度 ${p.grbl?.$120 ?? "-"}/${p.grbl?.$122 ?? "-"}`
    : "模式里包括书写速度、空走速度、下压、抬笔高度、停顿、曲线精度和机器加速度。笔高定位不在里面，开机后仍要做一次。";
}
$("profile").onchange = () => loadProfiles($("profile").value).catch(() => {});
$("apply-profile").onclick = run(async () => {
  const name = $("profile").value;
  if (!name) throw new Error("先选一个模式");
  await api("/api/profiles/apply", { name });
  await loadMachine(); await readAcc().catch(() => {}); draw();
  toast(`已切换到「${name}」`);
});
$("save-profile").onclick = run(async () => {
  const name = prompt("给现在这套设置起个名字（同名会覆盖）", $("profile").value || "稳定模式");
  if (!name) return;
  await api("/api/profiles/save", { name: name.trim() });
  await loadProfiles(name.trim()); toast(`已存为「${name.trim()}」`);
});
$("del-profile").onclick = run(async () => {
  const name = $("profile").value;
  if (!name || !confirm(`删除模式「${name}」？（只删这个预设，不影响机器现在的设置）`)) return;
  await api("/api/profiles/delete", { name });
  await loadProfiles(); toast("已删除");
});

const JOB = { idle: "还没开始", running: "正在写", paused: "已暂停", done: "写完了", stopped: "已停止", error: "出错了" };
function fmt(s) { s = Math.max(0, Math.round(s)); return s >= 60 ? `${Math.floor(s / 60)} 分 ${s % 60} 秒` : `${s} 秒`; }
async function poll() {
  try { [st, fleetList] = await Promise.all([api("/api/state"), api("/api/fleet")]); } catch { return; }
  if (st.id !== MID) { MID = st.id; localStorage.setItem("xzt-machine", MID); }
  renderFleet();
  const on = st.connected, j = st.job, busyJob = j.state === "running" || j.state === "paused";
  $("conn-badge").textContent = on ? `${st.name} · 已连接 · ${st.status.state}` : `${st.name} · 未连接`;
  $("write").textContent = `用「${st.name}」写这一页 ✎`;
  $("conn-badge").classList.toggle("on", on);
  $("connect").textContent = on ? "断开" : "连接";
  $("machine-info").textContent = on ? `${st.version.replace(/^\[VER:|:?\]$/g, "") || "GRBL"} · 位置 X${st.status.x.toFixed(1)} Y${st.status.y.toFixed(1)} Z${st.status.z.toFixed(1)}` : "未连接";
  document.querySelectorAll("[data-jog], [data-z], #touch, #pen-down, #pen-up").forEach((b) => (b.disabled = !on || busyJob));
  $("pen-down").disabled = !on || busyJob || st.status.state !== "Idle";
  $("write").disabled = !on || busyJob || st.status.state !== "Idle";
  $("apply-profile").disabled = !on || busyJob;
  $("ftest-write").disabled = !on || busyJob || st.status.state !== "Idle";
  $("save-profile").disabled = !on || busyJob;
  $("pause").disabled = j.state !== "running";
  $("resume").disabled = j.state !== "paused";
  $("stop").disabled = !on;
  $("bar").style.width = j.total ? `${(j.done / j.total) * 100}%` : "0";
  let info = JOB[j.state] || j.state;
  if (j.title) info = `${j.title} · ${info}`;
  if (busyJob && j.total) info += ` ${Math.round((j.done / j.total) * 100)}%` + (j.eta ? ` · 还要约 ${fmt(j.eta)}` : "");
  if (j.state === "error") info += `：${j.error}`;
  $("job-info").textContent = info;
}

// ---------------------------------------------------------------- start
// Font pickers: a list where every entry shows what the machine would draw in that font.
const pickers = [];
const showAll = () => localStorage.getItem("xzt-allfonts") === "1";
function buildPicker(box, fonts) {
  const kind = box.dataset.kind, sel = box.querySelector("select"), btn = box.querySelector(".fp-btn"), list = box.querySelector(".fp-list");
  const img = (id) => `<img alt="" loading="lazy" src="/api/font-preview?v=2&kind=${kind}&id=${encodeURIComponent(id)}">`;
  let shown = fonts;
  // customers see the shop's own picks; "显示全部字体" opens the whole library. A font that is already selected always stays listed.
  const render = (keep) => {
    const cur = keep ?? sel.value;
    // Homework is not a shop order, so math mode lists every Chinese font.
    shown = fonts.filter((e) => showAll() || (MODE === "math" && kind === "zh") || e.shop === true || e.shop === kind || e.id === cur);
    sel.innerHTML = shown.map((e) => `<option value="${e.id}">${e.name}</option>`).join("");
    list.innerHTML = shown.map((e) => `<div class="fp-item" data-id="${e.id}"><span class="fp-name">${e.name}</span>${img(e.id)}</div>`).join("");
    if (shown.some((e) => e.id === cur)) sel.value = cur;
  };
  render();
  const sync = () => {
    const e = shown.find((f) => f.id === sel.value) || shown[0];
    btn.innerHTML = `<span class="fp-name">${e.name}</span>${img(e.id)}<b>▾</b>`;
    list.querySelectorAll(".fp-item").forEach((i) => i.classList.toggle("on", i.dataset.id === e.id));
  };
  btn.onclick = () => {
    const open = list.hidden;
    pickers.forEach((p) => (p.list.hidden = true));
    list.hidden = !open;
    if (open) list.querySelector(".on")?.scrollIntoView({ block: "nearest" });
  };
  list.onclick = (ev) => {
    const item = ev.target.closest(".fp-item");
    if (!item) return;
    sel.value = item.dataset.id; list.hidden = true; sync();
    sel.dispatchEvent(new Event("change"));
  };
  pickers.push({ sel, list, sync, render });
}
document.addEventListener("click", (e) => { if (!e.target.closest(".fp")) pickers.forEach((p) => (p.list.hidden = true)); });

async function loadFonts() {
  const f = await api("/api/fonts");
  document.querySelectorAll(".fp").forEach((box) => buildPicker(box, f[box.dataset.kind]));
}

(async function init() {
  await Promise.all([loadPresets(), loadFonts()]);
  const saved = JSON.parse(localStorage.getItem(SAVE_KEY) || "null");
  if (saved) {
    setMode(saved.mode || "text");
    fill(saved); $("text").value = saved.text || "";$("hand").value = saved.hand ?? 1; $("mess").value = saved.mess ?? 1;
    $("preset").value = saved.preset ?? "custom";
    pickers.forEach((p) => { const v = saved[p.sel.id]; if (v) p.render(v); });
    for (const id of FONT_IDS) if (saved[id]) $(id).value = saved[id];
  } else {
    fill({ indent: 2, gap: 0, ...presetList[0] }); $("preset").value = 0;
    $("text").value = "永字八法，写字台第一次试写。\n小抄铺的第一台写字机，从今天开始用自己的软件写字。";
  }
  pickers.forEach((p) => { p.render(p.sel.value); p.sync(); });
  $("all-fonts").checked = showAll();
  $("all-fonts").onchange = () => {
    localStorage.setItem("xzt-allfonts", $("all-fonts").checked ? "1" : "0");
    pickers.forEach((p) => { p.render(); p.sync(); });
  };
  await Promise.all([loadProfiles().catch(() => {}), loadPorts().catch(() => {}), loadMachine().catch(() => {})]);
  draw(); poll(); setInterval(poll, 800);
})();


// ---------------------------------------------------------------- 文字 / 数学作业
function setMode(mode) {
  MODE = mode === "math" ? "math" : "text";
  const math = MODE === "math";
  document.querySelectorAll("#modes [data-mode]").forEach((b) => b.classList.toggle("on", b.dataset.mode === MODE));
  $("shortbar").hidden = !math; $("math-help").hidden = !math; $("mathbar").hidden = math;
  pickers.forEach((p) => { p.render(); p.sync(); });     // homework offers every Chinese font, not just the shop's
}
$("modes").addEventListener("click", (e) => {
  const b = e.target.closest("[data-mode]"); if (!b || b.dataset.mode === MODE) return;
  setMode(b.dataset.mode); refresh();
});
// Shorthand buttons just type at the cursor; with () the cursor lands inside the brackets.
$("shortbar").addEventListener("click", (e) => {
  const b = e.target.closest("[data-s]"); if (!b) return;
  const box = $("text"), t = box.value, a = box.selectionStart, z = box.selectionEnd;
  let ins = b.dataset.s;
  if (ins.includes("\n") && a > 0 && t[a - 1] !== "\n") ins = "\n" + ins;     // blocks start on their own line
  box.value = t.slice(0, a) + ins + t.slice(z);
  const at = a + ins.length - (ins.endsWith("()") ? 1 : 0);
  box.focus(); box.setSelectionRange(at, at);
  box.dispatchEvent(new Event("input", { bubbles: true }));
});

// ---------------------------------------------------------------- formula buttons
// Put a LaTeX template at the cursor, wrapping it in $…$ unless the cursor is already inside a formula.
$("mathbar").addEventListener("click", (e) => {
  const b = e.target.closest("[data-tex]"); if (!b) return;
  const box = $("text"), t = box.value, a = box.selectionStart, z = box.selectionEnd;
  const line = t.slice(t.lastIndexOf("\n", a - 1) + 1, a);
  const inside = (line.replaceAll("$$", "$").split("$").length - 1) % 2 === 1;
  const tex = b.dataset.tex, mark = /cases|matrix|array/.test(tex) ? "$$" : "$";
  const ins = inside ? tex : mark + tex + mark;
  box.value = t.slice(0, a) + ins + t.slice(z);
  box.focus();
  box.setSelectionRange(a + ins.length, a + ins.length);
  box.dispatchEvent(new Event("input", { bubbles: true }));
});

// ---------------------------------------------------------------- order code import
// Word import: the file goes to the server as raw bytes, text with $formulas$ comes back.
$("docx-go").onclick = () => $("docx-file").click();
$("docx-file").addEventListener("change", run(async () => {
  const f = $("docx-file").files[0]; $("docx-file").value = "";
  if (!f) return;
  if (!/\.docx$/i.test(f.name)) throw new Error("请选 .docx 文件（旧的 .doc 先在 Word 里另存为 .docx）");
  if ($("text").value.trim() && !confirm("用 Word 里的内容替换现在文字框里的内容？")) return;
  const res = await fetch("/api/import-docx", { method: "POST", body: f });
  const r = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof r.detail === "string" ? r.detail : "导入失败");
  const n = r.notes;
  $("text").value = r.text;
  if (n.formulas) setMode("math");
  const warn = [];
  if (n.failed) warn.push(`${n.failed} 个公式写不出来（预览里标红）`);
  if (n.objects) warn.push(`${n.objects} 个旧式公式或嵌入对象没读到（MathType 等）`);
  if (n.pictures) warn.push(`${n.pictures} 张图片没读到`);
  if (n.symbols) warn.push(`${n.symbols} 个“插入符号”没读到`);
  $("docx-note").textContent = `已导入 ${f.name}：${n.formulas || 0} 个公式。` + (warn.length ? "注意：" + warn.join("，") + "。请对照原稿核对。" : "请对照原稿核对一遍。");
  $("docx-note").classList.toggle("bad", warn.length > 0);
  page = 1; refresh();
}));

$("code-go").onclick = run(async () => {
  const r = await api("/api/import-code", { code: $("code-in").value });
  if (r.text) $("text").value = r.text;
  pickers.forEach((p) => {
    const lang = p.sel.id.replace("font_", "");
    const want = lang === "zh" ? r.font_zh : lang === "en" ? r.font_en : (r.extra[lang] || {}).font || "";
    if (want) { p.render(want); p.sel.value = want; p.sync(); }
  });
  const esc = (s) => String(s ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  $("ordercard").innerHTML = `<b>No.${esc(r.no)}</b> · ${r.chars} 字 × ${r.copies} 份 · ${esc(r.paper)}<br>`
    + `字迹：${[r.style, r.style_en, ...Object.values(r.extra).map((x) => x.name)].filter(Boolean).map(esc).join(" · ")}<br>`
    + (r.format_req ? `<span class="req">格式要求：${esc(r.format_req)}</span><br>` : "")
    + (r.file_range ? `抄写范围：${esc(r.file_range)}<br>` : "")
    + (r.remark ? `备注：${esc(r.remark)}<br>` : "")
    + `送到：${esc(r.deliver_to)} · ${esc(r.due)}`;
  $("ordercard").hidden = false;
  $("code-in").value = ""; $("importer").open = false;
  if (!r.text) toast("这个订单码里没有文字（原文已清除，或客户上传的是文件）", true);
  else toast(`已导入 No.${r.no}`);
  refresh();
});
$("code-in").addEventListener("paste", () => setTimeout(() => { if ($("code-in").value.trim().startsWith("XZT1:")) $("code-go").click(); }, 50));

// ---------------------------------------------------------------- edit on the preview
// A paragraph can start with 【居中】 / 【右对齐】 / 【缩进N】; the toolbar writes them so the text stays the single source of truth.
const TAGS = /^(?:【(?:居中|右对齐|缩进\d+)】)+/;
let cur = null;            // paragraph being edited: start index in the textarea
function paraAt(p) {
  const t = $("text").value;
  let e = t.indexOf("\n", p); if (e < 0) e = t.length;
  const raw = t.slice(p, e).replace(/^\s+/, ""), lead = t.slice(p, e).length - raw.length;
  const m = raw.match(TAGS), tags = m ? m[0] : "";
  return { p, e, lead, tags, body: raw.slice(tags.length).trim(),
    align: tags.includes("居中") ? "c" : tags.includes("右对齐") ? "r" : "",
    indent: (tags.match(/缩进(\d+)/) || [])[1] };
}
function setPara(p, { align, indent, body }) {
  const t = $("text").value, o = paraAt(p);
  const tag = (align === "c" ? "【居中】" : align === "r" ? "【右对齐】" : "") + (!align && indent !== undefined && indent !== "" ? `【缩进${indent}】` : "");
  $("text").value = t.slice(0, p) + tag + (body ?? o.body) + t.slice(o.e);
  refresh();
}
function closeFmt() { $("fmt").hidden = true; document.querySelectorAll(".hit.row.sel").forEach((r) => r.classList.remove("sel")); cur = null; }
function markSel() { document.querySelectorAll(".hit.row").forEach((r) => r.classList.toggle("sel", cur !== null && Number(r.dataset.p) === cur)); }
function renderFmt(s) {
  const p = cur, o = paraAt(p), blank = !o.body, box = $("fmt");
  const def = Number($("indent").value) || 0, ind = o.indent !== undefined ? Number(o.indent) : def;
  box.innerHTML = `<h4>${blank ? "空行" : "这一段"}<button type="button" data-x title="关闭">×</button></h4>`
    + (blank ? "" : `<textarea id="fmt-text" spellcheck="false">${o.body.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</textarea>`)
    + `<div class="btns">`
    + (blank ? `<button class="ghost" data-a="del">删掉这个空行</button>` :
      `<button class="ghost ${o.align === "c" ? "on" : ""}" data-a="c">居中</button><button class="ghost ${o.align === "r" ? "on" : ""}" data-a="r">右对齐</button><button class="ghost ${!o.align ? "on" : ""}" data-a="l">靠左</button>`
      + (o.align ? "" : `<span>缩进</span><button class="ghost" data-a="i-">−</button><output>${ind}</output><button class="ghost" data-a="i+">+</button><span>字</span>`))
    + `<button class="ghost" data-a="above">上面空一行</button>` + (blank ? "" : `<button class="ghost" data-a="below">下面空一行</button>`)
    + `</div>`;
  markSel();
  const ta = $("fmt-text");
  if (ta && s !== undefined) { ta.focus(); const at = s - o.p - o.lead - o.tags.length; if (at >= 0) ta.setSelectionRange(Math.min(at, ta.value.length), Math.min(at, ta.value.length)); }
}
function openFmt(ev, p, s) {
  cur = p; renderFmt(s);
  const box = $("fmt"), card = box.parentElement.getBoundingClientRect();
  box.hidden = false;
  const w = 300, x = Math.min(Math.max(8, ev.clientX - card.left - w / 2), card.width - w - 8);
  box.style.left = x + "px"; box.style.top = Math.max(8, ev.clientY - card.top + 14) + "px";
}
$("paper").addEventListener("click", (ev) => {
  const hit = ev.target.closest(".hit"); if (!hit) { closeFmt(); return; }
  openFmt(ev, Number(hit.dataset.p), Number(hit.dataset.s));
});
$("fmt").addEventListener("click", (ev) => {
  if (ev.target.closest("[data-x]")) { closeFmt(); return; }
  const b = ev.target.closest("[data-a]"); if (!b || cur === null) return;
  const p = cur, o = paraAt(p), t = $("text").value, a = b.dataset.a;
  const keepBody = $("fmt-text") ? $("fmt-text").value.replace(/\r/g, "").trim() : o.body;
  if (a === "c" || a === "r") setPara(p, { align: o.align === a ? "" : a, body: keepBody });
  else if (a === "l") setPara(p, { align: "", indent: undefined, body: keepBody });
  else if (a === "i-" || a === "i+") {
    const def = Number($("indent").value) || 0, now = o.indent !== undefined ? Number(o.indent) : def;
    setPara(p, { align: "", indent: Math.max(0, Math.min(12, now + (a === "i+" ? 1 : -1))), body: keepBody });
  } else if (a === "above") { $("text").value = t.slice(0, p) + "\n" + t.slice(p); refresh(); closeFmt(); return; }
  else if (a === "below") { $("text").value = t.slice(0, o.e) + "\n" + t.slice(o.e); refresh(); closeFmt(); return; }
  else if (a === "del") { $("text").value = p >= t.length ? t.slice(0, Math.max(0, p - 1)) : t.slice(0, p) + t.slice(p + 1); refresh(); closeFmt(); return; }
  renderFmt();
});
$("fmt").addEventListener("change", (ev) => {
  if (ev.target.id !== "fmt-text" || cur === null) return;
  setPara(cur, { align: paraAt(cur).align, indent: paraAt(cur).indent, body: ev.target.value.replace(/\r/g, "").trim() });
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeFmt(); });


// ---------------------------------------------------------------- several machines
let fleetList = [], fleetKey = "";
const STATE_TXT = { running: "写字中", paused: "已暂停", error: "出错了", done: "写完了", stopped: "已停止" };
function renderFleet() {
  const key = JSON.stringify(fleetList.map((r) => [r.id, r.name, r.connected, r.state, r.job.state, r.job.done, r.job.total])) + MID;
  if (key === fleetKey) return;
  fleetKey = key;
  $("fleet").innerHTML = fleetList.map((r) => {
    const busy = r.job.state === "running" || r.job.state === "paused";
    const pct = r.job.total ? Math.round((r.job.done / r.job.total) * 100) : 0;
    const txt = busy ? `${STATE_TXT[r.job.state]} ${pct}%` : r.connected ? (STATE_TXT[r.job.state] || "空闲") : "未连接";
    return `<button type="button" class="rig ${r.id === MID ? "on" : ""} ${busy ? "busy" : r.connected ? "ok" : ""}" data-id="${r.id}">`
      + `<i></i><b>${r.name}</b><small>${txt}</small>${busy ? `<em style="width:${pct}%"></em>` : ""}</button>`;
  }).join("") + `<button type="button" class="rig add" id="add-rig" title="添加一台写字机">＋</button>`;
}
async function switchMachine(id) {
  MID = id; localStorage.setItem("xzt-machine", id); fleetKey = "";
  await poll();
  const rig = fleetList.find((r) => r.id === id);
  if (rig && rig.port && [...$("port").options].some((o) => o.value === rig.port)) $("port").value = rig.port;
  $("touch-info").textContent = "一点一点把笔往下降，碰到纸就停，然后点上面的按钮。（也可以用 PageUp / PageDown）";
  await loadMachine().catch(() => {});
  $("acc-xy").value = ""; $("acc-z").value = "";
  draw();
}
$("fleet").addEventListener("click", run(async (e) => {
  if (e.target.closest("#add-rig")) {
    const name = prompt("新机器叫什么？", `${fleetList.length + 1} 号机`);
    if (name === null) return;
    const r = await api("/api/fleet/add", { name });
    toast("已添加，参数先照第一台的来，记得做一次笔高定位");
    return switchMachine(r.id);
  }
  const b = e.target.closest(".rig[data-id]");
  if (b && b.dataset.id !== MID) await switchMachine(b.dataset.id);
}));
$("rename-rig").onclick = run(async () => {
  const cur = fleetList.find((r) => r.id === MID);
  const name = prompt("改个名字", cur ? cur.name : "");
  if (!name || !name.trim()) return;
  fleetList = await api("/api/fleet/rename", { id: MID, name: name.trim() });
  fleetKey = ""; poll();
});
$("remove-rig").onclick = run(async () => {
  const cur = fleetList.find((r) => r.id === MID);
  if (!confirm(`确定把「${cur ? cur.name : MID}」从写字台里移除吗？机器本身不受影响，它的参数会被删除。`)) return;
  fleetList = await api("/api/fleet/remove", { id: MID });
  await switchMachine(fleetList[0].id);
});


// ---------------------------------------------------------------- 笔的力度
// Same pressure curve as gcode.nib_profile (without the per-stroke variation), for the drawing only.
function nibDepth(s, L, press, nib) {
  if (nib <= 0) return press;
  const ease = (t) => t * t * (3 - 2 * t);
  const top = press * (1 + 0.22 * nib), low = Math.max(0.15, press * (1 - 0.5 * Math.min(nib, 1.4)));
  const e = Math.min(1, 0.25 * L), x = Math.min(2.2, 0.4 * L);
  if (s < e) return top + (press - top) * ease(s / e);
  if (s > L - x) return press + (low - press) * ease((s - (L - x)) / x);
  return press;
}
function forceValues() {
  const v = (id) => Number($(id).value);
  const touch = MACH ? MACH.touch : 1.8;
  const press = v("f-press"), lift = v("f-lift"), follow = v("f-follow"), nib = v("f-nib");
  const want = touch - lift - follow * press;
  return { touch, press, lift, follow, nib, zDown: touch + press, zUp: Math.max(0, want), capped: want < -0.005 };
}
const f2 = (x) => (Math.round(x * 100) / 100).toString();
function renderForce() {
  if (!$("force-fig")) return;
  const F = forceValues();
  $("f-press-o").textContent = F.press.toFixed(1);
  $("f-lift-o").textContent = F.lift.toFixed(1);
  $("f-follow-o").textContent = F.follow.toFixed(1);
  $("f-nib-o").textContent = F.nib.toFixed(1);
  // side view: x = along one stroke, y = pen height (Z grows downwards, like the machine)
  const W = 300, top = 18, deep = F.touch + F.press * (1 + 0.22 * F.nib) + 0.25;
  const k = 74 / Math.max(deep, 2.2), Y = (z) => top + z * k;
  const L = 10, x0 = 78, x1 = 238, X = (s) => x0 + (s / L) * (x1 - x0);
  const pts = [[14, Y(F.zUp)], [56, Y(F.zUp)]];
  for (let i = 0; i <= 60; i++) { const s = (i / 60) * L; pts.push([X(s), Y(F.touch + nibDepth(s, L, F.press, F.nib))]); }
  pts.push([260, Y(F.zUp)], [W - 14, Y(F.zUp)]);
  // the ink this leaves: width follows the depth
  const up = [], dn = [], cy = 132;
  for (let i = 0; i <= 60; i++) {
    const s = (i / 60) * L, w = (1.2 + 4.6 * Math.min(1.6, nibDepth(s, L, F.press, F.nib) / Math.max(F.press, 0.1))) * Math.min(1.5, 0.55 + F.press / 3);
    const x = X(s), y = cy + Math.sin(s / 2.2) * 2.5;
    up.push(`${x.toFixed(1)},${(y - w / 2).toFixed(1)}`); dn.unshift(`${x.toFixed(1)},${(y + w / 2).toFixed(1)}`);
  }
  const yp = Y(F.touch), yu = Y(F.zUp), yd = Y(F.zDown);
  $("force-fig").innerHTML = `<svg viewBox="0 0 ${W} 150" role="img">
    <line class="ff-z0" x1="10" x2="${W - 10}" y1="${top}" y2="${top}"/><text class="ff-t" x="${W - 12}" y="${top - 5}" text-anchor="end">Z0 · 最高处</text>
    <rect class="ff-paper" x="10" y="${yp}" width="${W - 20}" height="${Math.max(4, 98 - yp)}"/>
    <line class="ff-surface" x1="10" x2="${W - 10}" y1="${yp}" y2="${yp}"/><text class="ff-t" x="12" y="${yp + 13}">纸面</text>
    <path class="ff-bracket" d="M44 ${yu} V${yp}"/><text class="ff-t ff-b" x="40" y="${(yu + yp) / 2 + 4}" text-anchor="end">${f2(F.touch - F.zUp)}</text>
    <path class="ff-bracket dn" d="M${x0 + 80} ${yp} V${yd}"/><text class="ff-t ff-b" x="${x0 + 86}" y="${(yp + yd) / 2 + 8}">${F.press.toFixed(1)}</text>
    <polyline class="ff-pen" points="${pts.map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" ")}"/>
    ${F.nib > 0 ? `<text class="ff-t ff-s" x="${X(0.3)}" y="${yd + 24}" text-anchor="middle">顿笔</text><text class="ff-t ff-s" x="${X(L - 0.9)}" y="${yd + 24}" text-anchor="middle">收笔</text>` : ""}
    <polygon class="ff-ink" points="${up.concat(dn).join(" ")}"/>
  </svg>`;
  $("force-info").className = "hint" + (F.capped ? " warn" : "");
  $("force-info").textContent = `纸面 Z${f2(F.touch)} · 落笔 Z${f2(F.zDown)} · 抬笔 Z${f2(F.zUp)}，笔尖离纸 ${f2(F.touch - F.zUp)} mm。` +
    (F.capped ? ` 抬笔已经顶到 Z0（Z 轴最高处），再加也抬不上去。想抬得更高：把笔在笔夹里往上装一点，再重新做“笔高定位”。` : "") +
    (F.nib > 0 ? ` 笔锋 ${F.nib.toFixed(1)}：起笔压深 ${f2(F.press * 0.22 * F.nib)} mm、稍慢，收笔逐渐提到只压 ${f2(Math.max(0.15, F.press * (1 - 0.5 * Math.min(F.nib, 1.4))))} mm。` : " 笔锋 0：整笔同样的力度。");
}
for (const id of ["f-press", "f-lift", "f-follow", "f-nib"]) {
  $(id).addEventListener("input", renderForce);
  $(id).addEventListener("change", run(async () => {
    const F = forceValues();
    await api("/api/machine", { press: F.press, lift: F.lift, lift_follow: F.follow, nib: F.nib });
    await loadMachine();
    toast(st.job && ["running", "paused"].includes(st.job.state) ? "已保存，下一页开始生效" : "力度已保存");
    draw(); if (VIEW === "ftest") loadTest();
  }));
}

// ---------------------------------------------------------------- 力度试写页
let VIEW = "page", TEST = null;
function setView(v) {
  VIEW = v;
  document.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
  for (const id of ["page-view", "pager", "page-hint"]) $(id).hidden = v !== "page";
  $("pv-progress").hidden = true;
  $("ftest-view").hidden = v !== "ftest";
  if (v === "ftest") {
    if (!$("ft-p0").value && MACH) {
      $("ft-p0").value = Math.max(0.2, Math.round((MACH.press - 0.6) * 10) / 10);
      $("ft-p1").value = Math.min(3, Math.round((MACH.press + 0.6) * 10) / 10);
      $("ft-lifts").value = [MACH.lift, MACH.lift + 0.5, MACH.lift + 1].map((x) => Math.round(x * 10) / 10).join(", ");
    }
    loadTest();
  }
}
document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
$("open-ftest").onclick = () => { setView("ftest"); $("ftest-view").scrollIntoView({ behavior: "smooth", block: "start" }); };
function testJob() {
  const a = Number($("ft-p0").value), b = Number($("ft-p1").value);
  const presses = [...new Set([0, 1, 2, 3, 4].map((i) => Math.round((a + ((b - a) * i) / 4) * 10) / 10))];
  const lifts = $("ft-lifts").value.split(/[,，\s]+/).map(Number).filter((x) => x > 0).slice(0, 4);
  return { presses, lifts, text: $("ft-text").value.trim() || "永和九年", font_zh: $("font_zh").value || "wenkai" };
}
let testTimer = 0;
for (const id of ["ft-p0", "ft-p1", "ft-lifts", "ft-text"]) $(id).addEventListener("input", () => { clearTimeout(testTimer); testTimer = setTimeout(loadTest, 400); });
const loadTest = run(async () => {
  const t = testJob();
  TEST = await api("/api/force-test", t);
  $("ftest-paper").innerHTML = TEST.svg;
  const cur = MACH ? [MACH.press, MACH.lift].map((x) => Math.round(x * 10) / 10) : [];
  $("ftest-paper").querySelectorAll("rect.cell").forEach((r) => {
    if (Number(r.dataset.press) === cur[0] && Number(r.dataset.lift) === cur[1]) r.classList.add("cur");
    r.addEventListener("click", run(async () => {
      const press = Number(r.dataset.press), lift = Number(r.dataset.lift);
      if (!confirm(`以后都用这一格的设置？\n力度 ${press} mm · 抬笔 ${lift} mm`)) return;
      await api("/api/machine", { press, lift });
      await loadMachine(); loadTest(); draw(); toast(`已改成力度 ${press}、抬笔 ${lift}`);
    }));
    r.innerHTML = `<title>力度 ${r.dataset.press} mm · 抬笔 ${r.dataset.lift} mm（点一下就用这一格）</title>`;
  });
  const capped = TEST.cells.filter((c) => c.capped).length;
  $("ftest-info").textContent = `试写块 ${Math.round(TEST.width)} × ${Math.round(TEST.height)} mm · ${TEST.stats}` +
    (capped ? ` · 淡红色的 ${capped} 格抬笔被 Z0 顶住，实际抬不到那么高` : "");
});
$("ftest-write").onclick = run(async () => {
  if (!TEST) await loadTest();
  const t = testJob(), deep = Math.max(...TEST.cells.map((c) => c.z_down)), high = Math.min(...TEST.cells.map((c) => c.z_up));
  if (!confirm(`在写字机上试写力度页？写字机会这样动：

1. 先抬笔到 Z${MACH.z_up}，把笔尖现在的位置当作试写块的左上角；
2. 向右、向下在 ${Math.round(TEST.width)} × ${Math.round(TEST.height)} mm 的范围里写 ${TEST.cells.length} 格（${t.presses.length} 种力度 × ${t.lifts.length} 种抬笔），落笔最深到 Z${deep}，抬笔最高到 Z${high}；
3. 写完抬笔，回到起点。预计 ${TEST.stats.split("预计 ")[1] || "两三分钟"}。

请确认：开机后做过笔高定位，笔尖下面留够这么大的空白纸，笔是抬起的。`)) return;
  await api("/api/force-test/write", t); toast("开始试写"); poll();
});
