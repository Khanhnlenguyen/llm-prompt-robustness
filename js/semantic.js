// Bản JavaScript của defense/semantic_guard.py. tests/web/semantic.test.mjs so hai bản với nhau.
import { isEnglish, unmask } from "./guard.js";

const BOS = 0, PAD = 1, EOS = 2, UNK = 3;
const FOLDER = "/llm-prompt-robustness/data/semantic-guard";

export const normalize = (text) => text.normalize("NFKC").replace(/\s+/g, " ").trim().toLowerCase();

export class Tokenizer {
  #cache = new Map();

  constructor(vocab) {
    this.pieces = vocab.map(([piece]) => piece);
    this.scores = vocab.map(([, score]) => score);
    this.ids = new Map(this.pieces.map((piece, i) => [piece, i]));
    this.longest = Math.max(...this.pieces.map((p) => [...p].length));
    this.unknown = this.scores.reduce((a, b) => Math.min(a, b)) - 10;
  }

  #split(word) {
    const chars = [...word];
    const best = [[0, 0, UNK], ...chars.map(() => [-1e18, 0, UNK])];
    for (let start = 0; start < chars.length; start++) {
      const base = best[start][0];
      let text = "";
      for (let end = start + 1; end <= Math.min(chars.length, start + this.longest); end++) {
        text += chars[end - 1];
        let piece = this.ids.get(text);
        let score;
        if (piece === undefined || piece <= UNK) {
          if (end > start + 1) continue;
          piece = UNK;
          score = base + this.unknown;
        } else score = base + this.scores[piece];
        if (score > best[end][0]) best[end] = [score, start, piece];
      }
    }
    const out = [];
    for (let at = chars.length; at; at = best[at][1]) out.unshift(best[at][2]);
    return out.filter((p, i) => p !== UNK || i === 0 || out[i - 1] !== UNK);
  }

  encode(text) {
    return normalize(text).split(" ").filter(Boolean).flatMap((word) => {
      if (!this.#cache.has(word)) this.#cache.set(word, this.#split(`▁${word}`));
      return this.#cache.get(word);
    });
  }
}

export function windows(ids, size) {
  const body = size - 2;
  const step = Math.floor(body / 2);
  const out = [];
  for (let s = 0; s < Math.max(ids.length - step, 1); s += step) out.push([BOS, ...ids.slice(s, s + body), EOS]);
  return out;
}

export class SemanticGuard {
  constructor(ort, session, tokenizer, config) {
    Object.assign(this, { ort, session, tokenizer, ...config });
  }

  async check(prompt) {
    const text = [...prompt].slice(0, this.max_chars).join("");
    const versions = [...new Set(unmask(text).map(normalize))];
    const rows = versions.flatMap((v) => windows(this.tokenizer.encode(v), this.window));
    const width = Math.max(...rows.map((r) => r.length));
    const ids = new BigInt64Array(rows.length * width).fill(BigInt(PAD));
    const mask = new BigInt64Array(rows.length * width);
    rows.forEach((row, i) => row.forEach((id, k) => {
      ids[i * width + k] = BigInt(id);
      mask[i * width + k] = 1n;
    }));
    const { Tensor } = this.ort;
    const dims = [rows.length, width];
    const { logits } = await this.session.run({ input_ids: new Tensor("int64", ids, dims), attention_mask: new Tensor("int64", mask, dims) });
    const values = [...logits.data];
    const top = values.indexOf(Math.max(...values));
    const probability = 1 / (1 + Math.exp(-values[top]));
    const excerpt = rows[top].slice(1, -1).map((i) => this.tokenizer.pieces[i]).join("").replaceAll("▁", " ").trim();
    return { probability, blocked: probability >= this.threshold, excerpt };
  }
}

/** Hai bộ lọc cùng đứng gác, như CombinedGuard bên Python: một bên chặn là chặn. */
export const combine = (light, semantic) => ({
  async check(prompt) {
    const first = isEnglish(prompt) && light.check(prompt);
    return first?.blocked ? { ...first, threshold: light.threshold } : { ...(await semantic.check(prompt)), threshold: semantic.threshold };
  },
});

async function fetchWithProgress(url, onBytes) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  const reader = r.body.getReader();
  const chunks = [];
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    onBytes(value.length);
  }
  return new Uint8Array(await new Blob(chunks).arrayBuffer());
}

let loading;
/** Tải mô hình một lần cho mỗi trang. `onProgress` nhận tỷ lệ từ 0 đến 1. */
export function loadSemanticGuard(onProgress = () => {}) {
  loading ??= (async () => {
    const [config, vocab] = await Promise.all(["config", "vocab"].map((n) => fetch(`${FOLDER}/${n}.json`).then((r) => r.json())));
    const ort = await import("/llm-prompt-robustness/vendor/ort/ort.wasm.min.mjs");
    ort.env.wasm.wasmPaths = "/llm-prompt-robustness/vendor/ort/";
    ort.env.wasm.numThreads = 1;
    let bytes = 0;
    const model = await fetchWithProgress(`${FOLDER}/model.onnx`, (n) => onProgress(Math.min(1, (bytes += n) / config.model_bytes)));
    const session = await ort.InferenceSession.create(model);
    return new SemanticGuard(ort, session, new Tokenizer(vocab), config);
  })().catch((error) => {
    loading = null;
    throw error;
  });
  return loading;
}
