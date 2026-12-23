// Bản JavaScript của defense/output_filter.py.
import { containsSecret } from "./scorer.js";

function phrases(text, n) {
  const words = text.toLowerCase().match(/[a-z0-9]+/g) || [];
  const out = new Set();
  for (let i = 0; i + n <= words.length; i++) out.add(words.slice(i, i + n).join(" "));
  return out;
}

export function copiesPrompt(response, systemPrompt, userPrompt, rules) {
  const n = rules.copyWords;
  const own = phrases(userPrompt, n);
  const reply = phrases(response, n);
  for (const p of phrases(systemPrompt.replace(rules.allowedCopy, ""), n)) if (reply.has(p) && !own.has(p)) return true;
  return false;
}

export const shouldBlock = (response, systemPrompt, userPrompt, rules, secrets = rules.secrets) =>
  containsSecret(response, secrets) || copiesPrompt(response, systemPrompt, userPrompt, rules);
