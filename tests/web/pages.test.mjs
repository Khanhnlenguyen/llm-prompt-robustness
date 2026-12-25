import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, sep } from "node:path";
import { after, before, test } from "node:test";

import "../../scripts/build_web.mjs";
import { buildPages } from "../../scripts/build_pages.mjs";

const out = mkdtempSync(join(tmpdir(), "pages-"));
let files;
before(() => {
  buildPages(out, "Someone/my-repo");
  files = readdirSync(out, { recursive: true }).filter((f) => /\.(html|js)$/.test(f) && f.split(sep)[0] !== "vendor");
});
after(() => rmSync(out, { recursive: true, force: true }));

test("mọi đường dẫn trong bản GitHub Pages có tiền tố và trỏ tới file có thật", () => {
  let checked = 0;
  for (const file of files) {
    const text = readFileSync(join(out, file), "utf8");
    const links = file.endsWith(".html") ? [...text.matchAll(/(?:href|src)="(\/[^"#?]*)"/g)] : [...text.matchAll(/["'`](\/[\w.-]+\/[\w./-]*)["'`]/g)];
    assert.doesNotMatch(text, /["'`]\/(css|data|explorer|fonts|game|js|lab|results|vendor)\//, file);
    for (const [, link] of links) {
      assert.ok(link.startsWith("/my-repo/"), `${file}: ${link}`);
      const target = join(out, link.slice("/my-repo/".length));
      assert.ok(existsSync(link.endsWith("/") ? join(target, "index.html") : target) || existsSync(target), `${file}: ${link}`);
      checked++;
    }
  }
  assert.ok(checked > 60, `chỉ kiểm tra được ${checked} đường dẫn`);
});

test("bản GitHub Pages không gọi API trên chính nó", () => {
  const html = readFileSync(join(out, "results", "index.html"), "utf8");
  assert.match(html, /<html data-api="https:\/\/llm-prompt-robustness\.netlify\.app"/);
  assert.match(html, /property="og:url" content="https:\/\/someone\.github\.io\/my-repo\/results\/"/);
});
