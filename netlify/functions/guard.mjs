import model from "../../web/data/guard.json" with { type: "json" };
import { guardApi } from "../../web/js/api.js";
import { Guard } from "../../web/js/guard.js";

const guard = new Guard(model);

export default async (request) => {
  const { status, data } = guardApi(await request.json().catch(() => null), guard);
  return Response.json(data, { status });
};

export const config = {
  path: "/api/guard",
  method: "POST",
  rateLimit: { windowLimit: 60, windowSize: 60, aggregateBy: ["ip", "domain"] },
};
