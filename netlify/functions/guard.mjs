import { Guard, isEnglish } from "../../web/js/guard.js";
import model from "../../web/data/guard.json" with { type: "json" };

const guard = new Guard(model);
const MAX = 20000;

export default async (request) => {
  const body = await request.json().catch(() => null);
  const text = body?.text;
  if (typeof text !== "string" || !text.trim() || text.length > MAX)
    return Response.json({ error: `Send JSON like {"text": "..."} with 1 to ${MAX} characters.` }, { status: 400 });
  const { probability, blocked, reasons } = guard.check(text);
  return Response.json({
    probability: Number(probability.toFixed(4)),
    threshold: guard.threshold,
    blocked,
    // false: văn bản không phải tiếng Anh, điểm không đáng tin
    reliable: isEnglish(text),
    reasons: reasons.map(([term, weight]) => ({ term, weight: Number(weight.toFixed(3)) })),
  });
};

export const config = {
  path: "/api/guard",
  method: "POST",
  rateLimit: { windowLimit: 60, windowSize: 60, aggregateBy: ["ip", "domain"] },
};
