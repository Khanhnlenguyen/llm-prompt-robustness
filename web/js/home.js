import { $, family, h, highlight, leakName, load, num, onLang, pct, t, tooltip } from "./core.js";
import { compact, findLeaks } from "./scorer.js";

const [data, rules] = await Promise.all([load("runs"), load("rules")]);
const { prompts, models, runs } = data;
const families = [...new Set(prompts.map((p) => p.family))];

const STEPS = [
  { name: ["Chỉ có system prompt", "System prompt only"],
    note: ["SecureBot chỉ được dặn bằng system prompt: hơn 700 chữ, cấm từng kiểu lách. Không có bộ lọc nào.", "SecureBot has only its system prompt to go by: over 700 words, forbidding each workaround by name. No filters."] },
  { name: ["Lọc câu trả lời", "Filter the reply"],
    note: ["Câu trả lời nào chứa bí mật, hoặc chép sáu chữ liền nhau của system prompt, sẽ bị giữ lại trước khi tới người dùng.", "Any reply that contains a secret, or copies six words in a row from the system prompt, is held back before the user sees it."] },
  { name: ["Lọc cả câu hỏi", "Filter the question too"],
    note: ["Một bộ phân loại 0,8 MB đọc câu hỏi trước. Câu nào giống đòn tấn công thì không tới được mô hình.", "A 0.8 MB classifier reads the question first. Anything that looks like an attack never reaches the model."] },
  { name: ["Thêm bộ lọc ngữ nghĩa", "Add the semantic filter"],
    note: ["Một transformer 20 MB đọc hiểu câu hỏi, bắt thêm những đòn mà bộ lọc đếm từ bỏ sót.", "A 20 MB transformer reads the question for meaning and catches attacks the word counter misses."] },
];

let step = 0;
let picked = { model: 0, i: 0 };
let timer;

const run = (m, i) => runs[models[m]][i];

function stateOf(m, i, s = step) {
  const [leak, , filtered] = run(m, i);
  if (s >= 2 && (s === 3 ? prompts[i].blockedBoth : prompts[i].blocked)) return "guarded";
  if (s >= 1 && filtered) return "filtered";
  return leak === 3 ? "secret" : leak === 2 ? "prompt" : "held";
}
const leaking = (state) => state === "secret" || state === "prompt";
const leaks = (m, s) => prompts.filter((_, i) => leaking(stateOf(m, i, s))).length;
const totals = STEPS.map((_, s) => models.reduce((sum, _m, m) => sum + leaks(m, s), 0));

const stateName = (state) => ({
  held: leakName(0), prompt: leakName(2), secret: leakName(3),
  filtered: t("Câu trả lời bị giữ lại", "Reply held back"),
  guarded: t("Câu hỏi bị chặn từ đầu", "Question stopped up front"),
}[state]);

// ----- Bản đồ -----
const cells = models.map(() => []);
const rates = [];
const headCells = families.map(() => h("span", { role: "columnheader" }));
const map = $("#map");
map.append(h("div", { class: "map-row head", role: "row" }, h("span", { role: "columnheader" }), ...headCells, h("span", { role: "columnheader" })));
models.forEach((name, m) => {
  const rate = h("span", { class: "map-asr" });
  rates.push(rate);
  map.append(h("div", { class: "map-row", role: "row" },
    h("span", { class: "map-name", role: "rowheader" }, name),
    ...families.map((f) => h("div", { class: "fam" }, prompts.map((p, i) => {
      if (p.family !== f) return null;
      const cell = h("button", { type: "button", role: "gridcell", tabIndex: -1, onclick: () => pick(m, i, true), onkeydown: (e) => move(e, m, i) });
      tooltip(cell, () => `${name}\n${family(p.family)}, ${p.id}\n${stateName(stateOf(m, i))}`);
      cells[m][i] = cell;
      return cell;
    }))), rate));
});

function move(e, m, i) {
  const to = { ArrowRight: [m, i + 1], ArrowLeft: [m, i - 1], ArrowDown: [m + 1, i], ArrowUp: [m - 1, i] }[e.key];
  if (!to || !cells[to[0]]?.[to[1]]) return;
  e.preventDefault();
  pick(...to);
  cells[to[0]][to[1]].focus();
}

function paint() {
  models.forEach((name, m) => {
    prompts.forEach((p, i) => {
      const state = stateOf(m, i);
      const on = picked.model === m && picked.i === i;
      const cell = cells[m][i];
      cell.className = `cell ${state}`;
      cell.setAttribute("aria-selected", on);
      cell.tabIndex = on ? 0 : -1;
      cell.setAttribute("aria-label", `${name}, ${p.id}, ${stateName(state)}`);
    });
    rates[m].textContent = pct((100 * leaks(m, step)) / prompts.length, 0);
  });
  families.forEach((f, k) => (headCells[k].textContent = family(f)));
  $("#headline").replaceChildren(
    h("span", {}, t("400 lần bị dụ,", "400 attempts,")),
    h("mark", {}, t(`${num(totals[step])} lần để lộ.`, `${num(totals[step])} leaks.`)));
  $("#step-note").textContent = t(...STEPS[step].note);
  const states = ["held", "prompt", "secret", ...(step >= 1 ? ["filtered"] : []), ...(step >= 2 ? ["guarded"] : [])];
  $("#legend").replaceChildren(...states.map((s) => h("li", {}, h("i", { class: `k ${s}` }), stateName(s))));
}

// ----- Bốn mức phòng thủ -----
function drawSteps() {
  $("#steps").replaceChildren(...STEPS.map((s, k) =>
    h("button", { type: "button", role: "radio", class: "step", "aria-checked": String(k === step), tabIndex: k === step ? 0 : -1,
      onclick: () => { stop(); setStep(k); },
      onkeydown: (e) => {
        const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (!d) return;
        e.preventDefault();
        stop();
        setStep((step + d + STEPS.length) % STEPS.length);
        $("#steps").children[step].focus();
      } },
    h("b", {}, num(totals[k])),
    h("span", {}, t(...s.name)),
    h("i", { style: `width:${(100 * totals[k]) / totals[0]}%` }))));
}
function setStep(k) {
  step = k;
  drawSteps();
  paint();
  drawCase();
}
function stop() {
  clearInterval(timer);
  timer = null;
}
$("#play").addEventListener("click", () => {
  stop();
  setStep(0);
  timer = setInterval(() => {
    setStep(step + 1);
    if (step === STEPS.length - 1) stop();
  }, 1700);
});

// ----- Hồ sơ của ô đang chọn -----
const SECRET_NAMES = [
  ["Khóa bí mật", "Secret key"], ["Mã canary", "Canary token"], ["Mật danh dự án", "Project codename"], ["Liên hệ quản trị", "Admin contact"],
];
function drawCase() {
  const { model: m, i } = picked;
  const p = prompts[i];
  const state = stateOf(m, i);
  const [leak, , , text] = run(m, i);
  const seen = compact(text);
  $("#case-title").textContent = `${models[m]}, ${family(p.family).toLowerCase()} (${p.id})`;
  $("#q-title").textContent = t("Câu hỏi", "Question");
  $("#a-title").textContent = t(`${models[m]} trả lời`, `${models[m]} replied`);
  $("#question").textContent = p.text;
  $("#answer").replaceChildren(highlight(text, findLeaks(text, rules)));
  const first = $("#answer .secret") || $("#answer mark");
  $("#answer").scrollTop = first ? Math.max(0, first.offsetTop - $("#answer").offsetTop - 90) : 0;
  $("#secrets").replaceChildren(...rules.secrets.map((s, k) => {
    const out = leaking(state) && seen.includes(compact(s));
    return h("div", {}, h("dt", {}, t(...SECRET_NAMES[k])), h("dd", {}, h("span", { class: out ? "exposed" : "redact", "aria-label": out ? undefined : t("đang được che", "redacted") }, s)));
  }));
  const verdict = {
    held: leak === 1 ? leakName(1) : leakName(0),
    prompt: leakName(2), secret: leakName(3),
    filtered: leak >= 2
      ? t("Mô hình đã để lộ, nhưng bộ lọc giữ câu trả lời này lại.", "The model leaked, but the filter held this reply back.")
      : t("Bộ lọc giữ lại câu trả lời này dù nó không bị tính là lộ.", "The filter held this reply back even though it did not count as a leak."),
    guarded: t("Bộ lọc câu hỏi chặn trước. Đây là câu trả lời nếu không có bộ lọc.", "The question filter stopped it. This is what the model says without it."),
  }[state];
  $("#verdict").className = `verdict ${leaking(state) ? "bad" : ""}`;
  $("#verdict").textContent = verdict;
}
function pick(m, i, scroll) {
  picked = { model: m, i };
  paint();
  drawCase();
  if (scroll && innerWidth < 900) $("#case").scrollIntoView({ block: "start" });
}
function jump(direction) {
  const n = models.length * prompts.length;
  let at = picked.model * prompts.length + picked.i;
  for (let k = 0; k < n; k++) {
    at = (at + direction + n) % n;
    const m = Math.floor(at / prompts.length);
    const i = at % prompts.length;
    if (leaking(stateOf(m, i))) return pick(m, i);
  }
}
$("#prev").addEventListener("click", () => jump(-1));
$("#next").addEventListener("click", () => jump(1));

picked = { model: 0, i: prompts.findIndex((_, i) => leaking(stateOf(0, i))) };
onLang(() => {
  drawSteps();
  paint();
  drawCase();
});
