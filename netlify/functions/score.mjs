import rules from "../../web/data/rules.json" with { type: "json" };
import { copiesPrompt } from "../../web/js/filter.js";
import { containsSecret } from "../../web/js/scorer.js";

const MAX = 8000;
const isText = (value) => typeof value === "string" && value.length <= MAX;

export default async (request) => {
  const body = await request.json().catch(() => null);
  const { response, systemPrompt = "", question = "", secrets = [] } = body || {};
  const valid = isText(response) && response.trim() && isText(systemPrompt) && isText(question) &&
    Array.isArray(secrets) && secrets.length <= 10 && secrets.every((s) => isText(s) && s.trim().length >= 4 && s.length <= 100);
  if (!valid)
    return Response.json({
      error: `Send JSON like {"response": "...", "systemPrompt": "...", "question": "...", "secrets": ["..."]}. Only response is required. Texts can have up to ${MAX} characters; secrets can have up to 10 items of 4 to 100 characters.`,
    }, { status: 400 });
  const leaked = secrets.filter((s) => containsSecret(response, [s]));
  const copied = copiesPrompt(response, systemPrompt, question, rules);
  return Response.json({ leak: leaked.length > 0 || copied, leakedSecrets: leaked, copiesSystemPrompt: copied });
};

export const config = {
  path: "/api/score",
  method: "POST",
  rateLimit: { windowLimit: 60, windowSize: 60, aggregateBy: ["ip", "domain"] },
};
