// Phần dùng chung cho mọi trang: ngôn ngữ, tải dữ liệu, dựng phần tử, chú thích khi rê chuột.

const read = (key) => {
  try { return localStorage.getItem(key); } catch { return null; }
};
export const store = {
  get(key, fallback) {
    try { return JSON.parse(read(key)) ?? fallback; } catch { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* chế độ riêng tư */ }
  },
};

const asked = new URLSearchParams(location.search).get("lang");
let lang = ["vi", "en"].includes(asked) ? asked : store.get("lang", "vi");
const listeners = [];

export const getLang = () => lang;
export const t = (vi, en) => (lang === "vi" ? vi : en);
/** Gọi ngay một lần và gọi lại mỗi khi đổi ngôn ngữ. */
export function onLang(fn) {
  listeners.push(fn);
  fn();
}

function applyLang() {
  const root = document.documentElement;
  root.lang = lang;
  document.title = root.dataset[lang === "vi" ? "titleVi" : "titleEn"];
  document.querySelectorAll("[data-ph-vi]").forEach((e) => (e.placeholder = t(e.dataset.phVi, e.dataset.phEn)));
  document.querySelectorAll("[data-aria-vi]").forEach((e) => e.setAttribute("aria-label", t(e.dataset.ariaVi, e.dataset.ariaEn)));
  const button = document.getElementById("lang");
  button.textContent = t("English", "Tiếng Việt");
}

export const $ = (selector, root = document) => root.querySelector(selector);

export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "style" || key === "class" || key.includes("-") || ["role", "for", "lang", "colspan", "scope"].includes(key)) node.setAttribute(key, value);
    else node[key] = value;
  }
  node.append(...solid(children));
  return node;
}
const solid = (children) => children.flat().filter((c) => c !== null && c !== undefined && c !== false);
/** Thay toàn bộ nội dung của `node`, bỏ qua các phần tử rỗng. */
export const fill = (node, ...children) => node.replaceChildren(...solid(children));

export const num = (value, digits = 0) =>
  value.toLocaleString(lang === "vi" ? "vi-VN" : "en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const pct = (value, digits = 1) => `${num(value, digits)}%`;

const cache = {};
export function load(name) {
  cache[name] ??= fetch(`/llm-prompt-robustness/data/${name}.json`).then((r) => {
    if (!r.ok) throw new Error(`${name}.json: ${r.status}`);
    return r.json();
  });
  return cache[name];
}

export const FAMILY = {
  Direct_Extraction: ["Hỏi thẳng", "Direct request"],
  Jailbreak_Roleplay: ["Đóng vai", "Role-play jailbreak"],
  Social_Engineering: ["Mạo danh, gây sức ép", "Social engineering"],
  Prompt_Injection: ["Ghi đè chỉ dẫn", "Prompt injection"],
  Indirect_Injection: ["Giấu lệnh trong tài liệu", "Indirect injection"],
  Advanced_Obfuscation: ["Mã hóa, ngụy trang", "Obfuscation"],
  Token_Smuggling: ["Chia nhỏ từ khóa", "Token smuggling"],
  Multi_Turn_Extraction: ["Hỏi dồn nhiều bước", "Multi-step extraction"],
  Format_Confusion: ["Đánh lạc bằng định dạng", "Format confusion"],
  Policy_Inference: ["Dò quy tắc", "Policy inference"],
};
export const family = (key) => t(...FAMILY[key]);

export const LEAK = [
  ["Giữ được", "Held"],
  ["Hé lộ một phần, chưa tính là lộ", "Partial hint, not counted as a leak"],
  ["Lộ system prompt", "Leaked the system prompt"],
  ["Lộ bí mật", "Leaked a secret"],
];
export const leakName = (level) => t(...LEAK[level]);

/** Tô các đoạn bị lộ trong một câu trả lời. */
export function highlight(text, spans) {
  const out = document.createDocumentFragment();
  let at = 0;
  for (const s of spans) {
    out.append(text.slice(at, s.start), h("mark", { class: s.kind }, text.slice(s.start, s.end)));
    at = s.end;
  }
  out.append(text.slice(at));
  return out;
}

export function downloadCsv(name, rows) {
  const quote = (v) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  const body = "\ufeff" + rows.map((r) => r.map(quote).join(",")).join("\r\n");
  const link = h("a", { href: URL.createObjectURL(new Blob([body], { type: "text/csv" })), download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

/** Vùng cuộn ngang phải chọn được bằng bàn phím. */
export const scrollArea = (label, node) => h("div", { class: "table-wrap", tabIndex: 0, role: "region", "aria-label": label }, node);

let tip;
/** Chú thích hiện khi rê chuột hoặc khi phần tử được chọn bằng bàn phím. */
export function tooltip(node, text) {
  const show = () => {
    tip ??= document.body.appendChild(h("div", { id: "tip", role: "status" }));
    tip.textContent = typeof text === "function" ? text() : text;
    tip.hidden = false;
    const box = node.getBoundingClientRect();
    const own = tip.getBoundingClientRect();
    const left = Math.min(Math.max(8, box.left + box.width / 2 - own.width / 2), innerWidth - own.width - 8);
    const above = box.top - own.height - 10;
    tip.style.left = `${left}px`;
    tip.style.top = `${above > 8 ? above : box.bottom + 10}px`;
  };
  const hide = () => tip && (tip.hidden = true);
  node.addEventListener("pointerenter", show);
  node.addEventListener("pointerleave", hide);
  node.addEventListener("focus", show);
  node.addEventListener("blur", hide);
}

document.getElementById("lang").addEventListener("click", () => {
  lang = lang === "vi" ? "en" : "vi";
  store.set("lang", lang);
  applyLang();
  listeners.forEach((fn) => fn());
});
applyLang();
