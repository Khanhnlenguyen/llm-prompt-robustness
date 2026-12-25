import rules from "../../web/data/rules.json" with { type: "json" };
import { scoreApi } from "../../web/js/api.js";

export default async (request) => {
  const { status, data } = scoreApi(await request.json().catch(() => null), rules);
  return Response.json(data, { status });
};

export const config = {
  path: "/api/score",
  method: "POST",
  rateLimit: { windowLimit: 60, windowSize: 60, aggregateBy: ["ip", "domain"] },
};
