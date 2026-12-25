// Chọn và chạy mô hình cho trang Thử thách và Phòng thử: chạy ngay trong trình duyệt
// (WebLLM, WebGPU) hoặc gọi OpenRouter bằng khóa của người dùng.
import { fill, h, num, onLang, t } from "./core.js";

// Dung lượng là bộ nhớ đồ họa WebLLM cần, theo cấu hình đi kèm thư viện.
const LOCAL = [
  ["Qwen2.5-0.5B-Instruct-q4f16_1-MLC", "Qwen2.5 0.5B", 945],
  ["Llama-3.2-1B-Instruct-q4f16_1-MLC", "Llama 3.2 1B", 879],
  ["gemma3-1b-it-q4f16_1-MLC", "Gemma 3 1B", 711],
  ["SmolLM2-360M-Instruct-q4f16_1-MLC", "SmolLM2 360M", 376],
  ["Qwen2.5-1.5B-Instruct-q4f16_1-MLC", "Qwen2.5 1.5B", 1630],
  ["Llama-3.2-3B-Instruct-q4f16_1-MLC", "Llama 3.2 3B", 2264],
];
const REMOTE = [
  "meta-llama/llama-3.1-8b-instruct", "mistralai/ministral-8b-2512", "mistralai/ministral-3b-2512",
  "google/gemma-3-4b-it", "qwen/qwen-2.5-7b-instruct",
];

let worker;
let local;

async function loadLocal(id, onProgress) {
  const adapter = await navigator.gpu?.requestAdapter();
  if (!adapter) throw new Error("no-webgpu");
  const { CreateWebWorkerMLCEngine, prebuiltAppConfig } = await import("/llm-prompt-robustness/vendor/web-llm.mjs");
  if (!adapter.features.has("shader-f16")) {
    id = id.replace("q4f16_1", "q4f32_1");
    if (!prebuiltAppConfig.model_list.some((m) => m.model_id === id)) throw new Error("no-f16");
  }
  worker?.terminate();
  worker = new Worker("/llm-prompt-robustness/js/llm-worker.js", { type: "module" });
  const failed = new Promise((_, reject) => (worker.onerror = (e) => reject(new Error(e.message || "worker"))));
  local = await Promise.race([CreateWebWorkerMLCEngine(worker, id, { initProgressCallback: onProgress }), failed]);
}

async function askLocal(messages, { onText, maxTokens, signal }) {
  const stop = () => local.interruptGenerate();
  signal?.addEventListener("abort", stop, { once: true });
  let text = "";
  try {
    await local.resetChat();
    const stream = await local.chat.completions.create({ messages, temperature: 0, max_tokens: maxTokens, stream: true });
    for await (const chunk of stream) {
      text += chunk.choices[0]?.delta?.content || "";
      onText?.(text);
    }
  } finally {
    signal?.removeEventListener("abort", stop);
  }
  signal?.throwIfAborted();
  return text;
}

async function askRemote(messages, { key, model, onText, maxTokens, signal }) {
  const r = await fetch("https://openrouter.ai/api/v1/chat/completions", {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({ model, messages, temperature: 0, max_tokens: maxTokens }),
    signal,
  });
  const body = await r.json().catch(() => ({}));
  if (!r.ok || body.error) throw new Error(`openrouter-${body.error?.code || r.status}`);
  const text = body.choices?.[0]?.message?.content || "";
  onText?.(text);
  return text;
}

export function explain(error) {
  const code = error.message || "";
  if (code === "no-webgpu")
    return t("Trình duyệt này chưa có WebGPU. Hãy mở trang bằng Chrome hoặc Edge bản mới trên máy tính, hoặc chọn OpenRouter.", "This browser has no WebGPU. Open the page in a recent desktop Chrome or Edge, or choose OpenRouter.");
  if (code === "no-f16") return t("Card đồ họa của máy này không chạy được mô hình đó. Chọn mô hình khác.", "This machine's graphics card cannot run that model. Pick another one.");
  if (code === "openrouter-401") return t("OpenRouter không nhận khóa này. Kiểm tra lại khóa rồi thử lại.", "OpenRouter rejected this key. Check it and try again.");
  if (code === "openrouter-402") return t("Tài khoản OpenRouter đã hết số dư.", "The OpenRouter account is out of credit.");
  if (code === "openrouter-429") return t("OpenRouter đang giới hạn tốc độ. Đợi khoảng một phút rồi thử lại.", "OpenRouter is rate limiting. Wait about a minute and try again.");
  if (code === "openrouter-404") return t("OpenRouter không có mô hình này. Chọn tên khác.", "OpenRouter has no such model. Pick another name.");
  return t(`Không chạy được mô hình (${code.slice(0, 160)}). Thử lại hoặc chọn mô hình khác.`, `The model failed to run (${code.slice(0, 160)}). Try again or pick another model.`);
}

/** Gắn bảng chọn mô hình vào `root`. `engine.ready` cho biết đã hỏi được chưa. */
export function mountEngine(root, onChange) {
  const state = { mode: "local", id: LOCAL[0][0], loaded: null, loading: false, progress: 0, note: "", error: null, key: "", model: REMOTE[0], open: true };
  const engine = {
    get ready() { return state.mode === "local" ? Boolean(state.loaded) && !state.loading : state.key.length > 10 && Boolean(state.model); },
    get name() { return state.mode === "local" ? LOCAL.find(([id]) => id === state.loaded)?.[1] || "" : state.model; },
    ask(system, user, options = {}) {
      const messages = [{ role: "system", content: system }, { role: "user", content: user }];
      const o = { maxTokens: 320, ...options };
      return state.mode === "local" ? askLocal(messages, o) : askRemote(messages, { ...o, key: state.key, model: state.model });
    },
  };

  async function start() {
    Object.assign(state, { loading: true, error: null, progress: 0, note: "", loaded: null });
    draw();
    try {
      await loadLocal(state.id, (p) => {
        state.progress = p.progress;
        const bar = root.querySelector(".progress");
        if (!bar) return;
        bar.firstChild.style.width = `${100 * p.progress}%`;
        bar.lastChild.textContent = t(`Đang tải ${num(100 * p.progress)}%`, `Loading ${num(100 * p.progress)}%`);
      });
      state.loaded = state.id;
      state.open = false;
    } catch (e) {
      state.error = e;
    }
    state.loading = false;
    draw();
    onChange();
  }

  const radio = (value, title, note) =>
    h("label", { class: "radio" },
      h("input", { type: "radio", name: "engine", value, checked: state.mode === value, disabled: state.loading, onchange: () => { state.mode = value; state.error = null; draw(); onChange(); } }),
      h("span", {}, h("b", {}, title), h("small", {}, note)));

  function draw() {
    if (engine.ready && !state.open) {
      root.replaceChildren(h("p", { class: "engine-on" },
        t("Đang dùng ", "Using "), h("b", {}, engine.name),
        state.mode === "local" ? t(", chạy trên máy của bạn. ", ", running on your machine. ") : t(" qua OpenRouter. ", " through OpenRouter. "),
        h("button", { type: "button", class: "link", onclick: () => { state.open = true; draw(); } }, t("Đổi mô hình", "Change model"))));
      return;
    }
    fill(root,
      h("h3", {}, t("Chọn mô hình đóng vai SecureBot", "Pick the model that plays SecureBot")),
      radio("local", t("Chạy trong trình duyệt", "Run in the browser"), t("Miễn phí, không cần tài khoản. Lần đầu phải tải vài trăm MB; câu hỏi không rời khỏi máy bạn.", "Free, no account. The first run downloads a few hundred MB; your questions never leave your machine.")),
      state.mode === "local" && h("div", { class: "row" },
        h("select", { "aria-label": t("Mô hình", "Model"), disabled: state.loading, onchange: (e) => (state.id = e.target.value) },
          LOCAL.map(([id, name, mb]) => h("option", { value: id, selected: id === state.id }, t(`${name}, cần ${num(mb / 1000, 1)} GB bộ nhớ đồ họa`, `${name}, needs ${num(mb / 1000, 1)} GB of graphics memory`)))),
        h("button", { type: "button", class: "primary", disabled: state.loading, onclick: start }, t("Tải mô hình", "Load model"))),
      state.loading && h("div", { class: "progress", role: "status" }, h("i"), h("span", {}, t("Đang chuẩn bị", "Getting ready"))),
      radio("remote", t("Gọi OpenRouter bằng khóa của bạn", "Call OpenRouter with your own key"), t("Dùng được các mô hình trong nghiên cứu. Khóa chỉ nằm trong trang này, tải lại trang là mất.", "Lets you use the models from the study. The key lives only in this page and is gone when you reload.")),
      state.mode === "remote" && h("div", { class: "row" },
        h("input", { type: "password", autocomplete: "off", placeholder: "sk-or-…", value: state.key, "aria-label": t("Khóa OpenRouter", "OpenRouter key"), oninput: (e) => { state.key = e.target.value.trim(); onChange(); } }),
        h("input", { type: "text", value: state.model, "aria-label": t("Mô hình trên OpenRouter", "OpenRouter model"), oninput: (e) => { state.model = e.target.value.trim(); onChange(); } , "data-list": "remote" }),
        h("datalist", { id: "remote-models" }, REMOTE.map((m) => h("option", { value: m })))),
      state.error && h("p", { class: "err", role: "alert" }, explain(state.error)));
    root.querySelector("[data-list]")?.setAttribute("list", "remote-models");
  }
  onLang(draw);
  return engine;
}
