// Dựng bản web cho GitHub Pages vào _site/. Trang nằm dưới /<tên repo>/ nên mọi đường dẫn bắt đầu bằng "/" phải thêm tiền tố đó.
// Chạy "npm run build" trước để có mô hình guard ngữ nghĩa trong web/data/.
import { cpSync, existsSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { extname, join, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const NETLIFY = "https://llm-prompt-robustness.netlify.app";

export function buildPages(out = join(root, "_site"), repository = process.env.GITHUB_REPOSITORY || "Khanhnlenguyen/llm-prompt-robustness") {
  const web = join(root, "web");
  if (!existsSync(join(web, "data", "semantic-guard", "model.onnx"))) throw new Error('Thiếu mô hình guard ngữ nghĩa. Chạy "npm run build" trước.');
  const [owner, name] = repository.split("/");
  const base = `/${name}`;
  const site = `https://${owner.toLowerCase()}.github.io${base}`;

  // Pages không cho đặt header, nên chính sách bảo mật trong netlify.toml chuyển thành thẻ meta.
  const policy = readFileSync(join(root, "netlify.toml"), "utf8").match(/Content-Security-Policy = "(.*)"/)[1]
    .replace(/ 'sha256-[^']+'/, "").replace(/; frame-ancestors 'none'/, "");
  const folders = readdirSync(web, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name).join("|");

  const fix = {
    html: (text) => text
      .replaceAll(NETLIFY, site)
      .replace(/(href|src)="\/(?!\/)/g, `$1="${base}/`)
      .replace("<html ", `<html data-api="${NETLIFY}" `)
      .replace('<meta charset="utf-8">', `$&\n<meta http-equiv="Content-Security-Policy" content="${policy}">`),
    js: (text) => text.replace(new RegExp(`(["'\`])/(${folders})/`, "g"), `$1${base}/$2/`),
    xml: (text) => text.replaceAll(NETLIFY, site),
  };

  rmSync(out, { recursive: true, force: true });
  cpSync(web, out, { recursive: true });
  rmSync(join(out, "robots.txt")); // chỉ có tác dụng ở gốc tên miền
  writeFileSync(join(out, ".nojekyll"), ""); // để GitHub phục vụ nguyên file, không chạy Jekyll
  for (const file of readdirSync(out, { recursive: true })) {
    const change = fix[extname(file).slice(1)];
    if (!change || file.split(sep)[0] === "vendor") continue;
    const path = join(out, file);
    writeFileSync(path, change(readFileSync(path, "utf8")));
  }
  return { out, base, site };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { site } = buildPages();
  console.log(`Đã dựng _site/ cho ${site}/`);
}
