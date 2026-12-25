import { WebWorkerMLCEngineHandler } from "/llm-prompt-robustness/vendor/web-llm.mjs";

const handler = new WebWorkerMLCEngineHandler();
self.onmessage = (message) => handler.onmessage(message);
