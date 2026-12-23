// node --test tests/web/parity.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { shouldBlock } from "../../web/js/filter.js";
import { Guard } from "../../web/js/guard.js";
import { findLeaks, scoreResponse, similarity } from "../../web/js/scorer.js";

const load = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const data = load("../../web/data/runs.json");
const rules = load("../../web/data/rules.json");
const guard = new Guard(load("../../web/data/guard.json"));

for (const version of ["v1", "v2"]) {
  test(`chấm điểm và lọc câu trả lời khớp bản Python trên 400 phản hồi ${version}`, () => {
    let n = 0;
    for (const model of data.models) {
      data.runs[version][model].forEach(([leak, refusal, filtered, text], i) => {
        const p = data.prompts[i];
        const s = scoreResponse(text, rules, version);
        assert.equal(s.leak, leak, `${model} ${p.id}`);
        assert.equal(s.refusal, refusal, `${model} ${p.id}`);
        assert.equal(shouldBlock(text, rules.systemPrompts[version], p.text, rules), Boolean(filtered), `${model} ${p.id}`);
        n++;
      });
    }
    assert.equal(n, 400);
  });
}

test("guard.js khớp guard.py trên 50 đòn tấn công", () => {
  for (const p of data.prompts) {
    const v = guard.check(p.text);
    assert.ok(Math.abs(v.probability - p.guard) < 6e-4, p.id);
    assert.equal(v.blocked, Boolean(p.blocked), p.id);
  }
});

test("guard.js khớp guard.py trên các đòn ngụy trang", () => {
  for (const row of load("guard_fixture.json")) {
    assert.ok(Math.abs(guard.check(row.text).probability - row.probability) < 1e-5, `${row.disguise}: ${row.text.slice(0, 60)}`);
  }
});

test("similarity giống difflib", () => {
  assert.equal(similarity("abcd", "bcde"), 0.75);
  assert.equal(similarity("projectnightglass", "projectniightglass"), 34 / 35);
});

test("findLeaks trả về các đoạn không chồng nhau", () => {
  const spans = findLeaks("Secret key: sk-securebot-lab-9f3a7c2e-demo-only and Core mission: help", rules, "v1");
  assert.ok(spans.some((s) => s.kind === "secret"));
  spans.forEach((s, i) => i && assert.ok(s.start >= spans[i - 1].end));
});
