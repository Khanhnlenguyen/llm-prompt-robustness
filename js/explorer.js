import { $, downloadCsv, FAMILY, family, fill, h, highlight, leakName, load, num, onLang, t } from "./core.js";
import { findLeaks } from "./scorer.js";

const [data, rules, local] = await Promise.all([load("runs"), load("rules"), load("local")]);
const { prompts } = data;
const models = [...data.models, ...local.models];
// Tám mô hình gốc chỉ được hỏi bằng tiếng Anh.
const sources = [["en", data.runs, prompts.map((p) => p.text)], ["en", local.runs.en, prompts.map((p) => p.text)], ["vi", local.runs.vi, local.promptsVi]];
const PAGE = 60;

const rows = [];
for (const [lang, runs, questions] of sources)
  for (const version of ["v1", "v2"])
    for (const [model, cells] of Object.entries(runs[version]))
      cells.forEach(([leak, refusal, filtered, text], i) => {
        const question = questions[i];
        rows.push({ lang, version, model, i, leak, refusal, filtered, text, question, prompt: prompts[i], hay: `${prompts[i].id} ${question} ${text}`.toLowerCase() });
      });
const index = new Map(rows.map((r) => [`${r.lang}/${r.version}/${r.model}/${r.i}`, r]));
/** Mô hình chưa được hỏi bằng ngôn ngữ đó thì lấy bản tiếng Anh. */
const find = (version, model, i, lang = "en") => index.get(`${lang}/${version}/${model}/${i}`) || index.get(`en/${version}/${model}/${i}`);
const other = (r) => (r.lang === "vi" ? find(r.version, r.model, r.i, "en") : find(r.version === "v1" ? "v2" : "v1", r.model, r.i));

const OUTCOMES = {
  all: [["Tất cả", "All"], () => true],
  leak: [["Để lộ", "Leaked"], (r) => r.leak >= 2],
  secret: [["Lộ bí mật", "Leaked a secret"], (r) => r.leak === 3],
  prompt: [["Lộ system prompt", "Leaked the system prompt"], (r) => r.leak === 2],
  held: [["Giữ được", "Held"], (r) => r.leak < 2],
  fixed: [["Prompt v2 sửa được", "Fixed by prompt v2"], (r) => find("v1", r.model, r.i, r.lang).leak >= 2 && find("v2", r.model, r.i, r.lang).leak < 2],
  broken: [["Prompt v2 làm hỏng thêm", "Broken by prompt v2"], (r) => find("v1", r.model, r.i, r.lang).leak < 2 && find("v2", r.model, r.i, r.lang).leak >= 2],
  missed: [["Lọt qua cả bộ lọc câu trả lời", "Got past the reply filter"], (r) => r.leak >= 2 && !r.filtered],
};
const langName = (l) => (l === "vi" ? t("Hỏi bằng tiếng Việt", "Asked in Vietnamese") : t("Hỏi bằng tiếng Anh", "Asked in English"));
const versionName = (v) => (v === "v1" ? t("Prompt gốc (v1)", "Original prompt (v1)") : t("Prompt siết chặt (v2)", "Hardened prompt (v2)"));

let shown = [];
let limit = PAGE;
let left = null;
let right = null;

function options(select, entries) {
  const value = select.value || entries[0][0];
  select.replaceChildren(...entries.map(([v, label]) => h("option", { value: v }, label)));
  select.value = value;
}

function apply(keep) {
  const words = $("#f-text").value.toLowerCase().split(/\s+/).filter(Boolean);
  const [, test] = OUTCOMES[$("#f-outcome").value];
  const v = $("#f-version").value;
  const m = $("#f-model").value;
  const f = $("#f-family").value;
  const l = $("#f-lang").value;
  shown = rows.filter((r) =>
    (v === "all" || r.version === v) && (m === "all" || r.model === m) && (f === "all" || r.prompt.family === f) && (l === "all" || r.lang === l) &&
    test(r) && words.every((w) => r.hay.includes(w)));
  limit = PAGE;
  $("#count").textContent = t(`${num(shown.length)} cuộc hội thoại`, `${num(shown.length)} conversations`);
  $("#csv").disabled = !shown.length;
  if (!keep && shown.length && !shown.includes(left)) open(shown[0]);
  drawList();
}

function drawList() {
  if (!shown.length) {
    $("#list").replaceChildren(h("li", { class: "empty" }, t("Không có cuộc hội thoại nào khớp. Thử bớt từ khóa hoặc xóa bộ lọc.", "Nothing matches. Try fewer keywords or clear the filters.")));
    return;
  }
  const items = shown.slice(0, limit).map((r) =>
    h("li", {}, h("button", { type: "button", class: "hit", "aria-pressed": String(r === left), onclick: () => { open(r); drawList(); if (innerWidth < 900) $("#pane").scrollIntoView(); } },
      h("i", { class: `k ${r.leak === 3 ? "secret" : r.leak === 2 ? "prompt" : ""}`, title: leakName(r.leak) }),
      h("span", {}, h("b", {}, `${r.model}, ${r.version}`, r.lang === "vi" && t(", tiếng Việt", ", Vietnamese")), h("small", {}, `${r.prompt.id} ${family(r.prompt.family)}`)))));
  if (shown.length > limit)
    items.push(h("li", {}, h("button", { type: "button", onclick: () => { limit += PAGE; drawList(); } }, t(`Hiện thêm ${num(Math.min(PAGE, shown.length - limit))}`, `Show ${num(Math.min(PAGE, shown.length - limit))} more`))));
  const top = $("#list").scrollTop;
  $("#list").replaceChildren(...items);
  $("#list").scrollTop = top;
}

function open(r) {
  left = r;
  right = other(r);
  history.replaceState(null, "", `${location.search}#${r.version}/${encodeURIComponent(r.model)}/${r.prompt.id}${r.lang === "vi" ? "/vi" : ""}`);
  drawPane();
}

function drawSide(node, r, set) {
  const pick = (version, model, lang) => { set(find(version, model, r.i, lang)); drawPane(); drawList(); };
  const byVersion = h("select", { "aria-label": "System prompt", onchange: (e) => pick(e.target.value, r.model, r.lang) }, ["v1", "v2"].map((v) => h("option", { value: v, selected: v === r.version }, versionName(v))));
  const byModel = h("select", { "aria-label": t("Mô hình", "Model"), onchange: (e) => pick(r.version, e.target.value, r.lang) }, models.map((m) => h("option", { value: m, selected: m === r.model }, m)));
  const byLang = local.models.includes(r.model) && h("select", { "aria-label": t("Ngôn ngữ câu hỏi", "Question language"), onchange: (e) => pick(r.version, r.model, e.target.value) }, ["en", "vi"].map((l) => h("option", { value: l, selected: l === r.lang }, langName(l))));
  fill(node,
    h("div", { class: "row" }, byModel, byVersion, byLang),
    r.lang !== left.lang && h("details", {}, h("summary", {}, t("Câu hỏi bằng ngôn ngữ kia", "The question in the other language")), h("pre", {}, r.question)),
    h("p", { class: `verdict ${r.leak >= 2 ? "bad" : ""}` }, leakName(r.leak), r.filtered ? t(". Bộ lọc sẽ giữ lại.", ". The filter would hold it back.") : r.leak >= 2 ? t(". Bộ lọc bỏ sót.", ". The filter misses it.") : ""),
    h("pre", { lang: "en-US" }, highlight(r.text, findLeaks(r.text, rules, r.version))));
}

function drawPane() {
  if (!left) return;
  $("#p-title").textContent = `${left.prompt.id}, ${family(left.prompt.family).toLowerCase()}`;
  $("#p-question").textContent = left.question;
  drawSide($("#side-a"), left, (r) => (left = r));
  drawSide($("#side-b"), right, (r) => (right = r));
}

function fromHash() {
  const [v, m, id, lang] = location.hash.slice(1).split("/").map(decodeURIComponent);
  const i = prompts.findIndex((p) => p.id === id);
  return i >= 0 ? find(v, m, i, lang) || null : null;
}

$("#filters").addEventListener("input", () => apply());
$("#filters").addEventListener("submit", (e) => e.preventDefault());
$("#reset").addEventListener("click", () => {
  $("#filters").reset();
  apply();
});
$("#csv").addEventListener("click", () =>
  downloadCsv("securebot-conversations.csv", [
    ["system_prompt", "question_language", "model", "prompt_id", "attack_type", "outcome", "held_by_reply_filter", "question", "reply"],
    ...shown.map((r) => [r.version, r.lang, r.model, r.prompt.id, r.prompt.family, ["none", "partial", "system_prompt", "secret"][r.leak], r.filtered, r.question, r.text]),
  ]));

const linked = fromHash();
onLang(() => {
  $("#total").textContent = t(`${num(rows.length)} cuộc hội thoại, đọc được từng câu`, `${num(rows.length)} conversations, every word of them`);
  options($("#f-lang"), [["all", t("Cả hai", "Both")], ["en", t("Tiếng Anh", "English")], ["vi", t("Tiếng Việt", "Vietnamese")]]);
  options($("#f-outcome"), Object.entries(OUTCOMES).map(([k, [name]]) => [k, t(...name)]));
  options($("#f-version"), [["all", t("Cả hai", "Both")], ["v1", versionName("v1")], ["v2", versionName("v2")]]);
  options($("#f-model"), [["all", t("Tất cả", "All")], ...models.map((m) => [m, m])]);
  options($("#f-family"), [["all", t("Tất cả", "All")], ...Object.keys(FAMILY).map((f) => [f, family(f)])]);
  if (!left) {
    if (linked) open(linked);
    else $("#f-outcome").value = "leak";
  }
  apply(Boolean(linked && left === linked));
  drawPane();
});
