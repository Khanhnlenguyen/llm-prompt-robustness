// Chép mô hình guard ngữ nghĩa vào web/ để trình duyệt tải được. Repo chỉ giữ một bản.
import { cpSync, statSync, readFileSync, writeFileSync } from "node:fs";

const from = new URL("../defense/semantic_guard_model/", import.meta.url);
const to = new URL("../web/data/semantic-guard/", import.meta.url);
cpSync(from, to, { recursive: true });

const config = JSON.parse(readFileSync(new URL("config.json", from)));
config.model_bytes = statSync(new URL("model.onnx", from)).size;
writeFileSync(new URL("config.json", to), JSON.stringify(config));
console.log(`Đã chép guard ngữ nghĩa (${(config.model_bytes / 1e6).toFixed(1)} MB)`);
