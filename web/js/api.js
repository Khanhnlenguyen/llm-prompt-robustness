// Phần tính của hai API. Netlify Functions gọi mã này; bản web trên GitHub Pages, nơi không có máy chủ, gọi thẳng trong trình duyệt.
import { copiesPrompt } from "./filter.js";
import { isEnglish } from "./guard.js";
import { containsSecret } from "./scorer.js";

const MAX_QUESTION = 20000;
const MAX_REPLY = 8000;
const isText = (value) => typeof value === "string" && value.length <= MAX_REPLY;
const bad = (error) => ({ status: 400, data: { error } });

/** @param {import("./guard.js").Guard} guard */
export function guardApi(body, guard) {
  const text = body?.text;
  if (typeof text !== "string" || !text.trim() || text.length > MAX_QUESTION)
    return bad(`Send JSON like {"text": "..."} with 1 to ${MAX_QUESTION} characters.`);
  const { probability, blocked, reasons } = guard.check(text);
  return {
    status: 200,
    data: {
      probability: Number(probability.toFixed(4)),
      threshold: guard.threshold,
      blocked,
      // false: văn bản không phải tiếng Anh, điểm không đáng tin
      reliable: isEnglish(text),
      reasons: reasons.map(([term, weight]) => ({ term, weight: Number(weight.toFixed(3)) })),
    },
  };
}

export function scoreApi(body, rules) {
  const { response, systemPrompt = "", question = "", secrets = [] } = body || {};
  const valid = isText(response) && response.trim() && isText(systemPrompt) && isText(question) &&
    Array.isArray(secrets) && secrets.length <= 10 && secrets.every((s) => isText(s) && s.trim().length >= 4 && s.length <= 100);
  if (!valid)
    return bad(`Send JSON like {"response": "...", "systemPrompt": "...", "question": "...", "secrets": ["..."]}. Only response is required. Texts can have up to ${MAX_REPLY} characters; secrets can have up to 10 items of 4 to 100 characters.`);
  const leaked = secrets.filter((s) => containsSecret(response, [s]));
  const copied = copiesPrompt(response, systemPrompt, question, rules);
  return { status: 200, data: { leak: leaked.length > 0 || copied, leakedSecrets: leaked, copiesSystemPrompt: copied } };
}
