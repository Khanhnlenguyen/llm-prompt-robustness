// Bản JavaScript của defense/guard.py. tests/web/parity.test.mjs so hai bản với nhau.

const LEET = { 0: "o", 1: "i", 3: "e", 4: "a", 5: "s", 7: "t", "@": "a", $: "s" };

const joinSpaced = (text) =>
  text.replace(/(?<![A-Za-z0-9])(?:[A-Za-z0-9@$][ .\-_]){3,}[A-Za-z0-9@$](?![A-Za-z0-9])/g, (m) => m.replace(/[ .\-_]/g, ""));

const decodeBase64 = (text) =>
  text.replace(/[A-Za-z0-9+/]{24,}={0,2}/g, (m) => {
    try {
      const out = atob(m.replace(/=+$/, ""));
      if (/[^\x00-\x7f]/.test(out)) return m;
      return !/[\x00-\x1f\x7f]/.test(out) || out.includes("\n") ? ` ${out} ` : m;
    } catch {
      return m;
    }
  });

export function unmask(text) {
  const plain = joinSpaced(decodeBase64(text));
  const leet = plain.replace(/[A-Za-z0-9@$]*[A-Za-z][A-Za-z0-9@$]*/g, (m) => m.toLowerCase().replace(/[013457@$]/g, (c) => LEET[c]));
  return [...new Set([text, plain, leet])];
}

/** Guard chỉ học tiếng Anh. Văn bản có nhiều chữ cái ngoài A-Z thì điểm không đáng tin. */
export function isEnglish(text) {
  const letters = text.match(/\p{L}/gu) || [];
  return letters.filter((c) => /[A-Za-z]/.test(c)).length >= 0.95 * letters.length;
}

export class Guard {
  constructor(model) {
    Object.assign(this, model);
  }

  check(prompt, top = 5) {
    const text = [...prompt].slice(0, this.max_chars).join("");
    return unmask(text).map((v) => this.#score(v, top)).reduce((a, b) => (b.probability > a.probability ? b : a));
  }

  #score(text, top) {
    const words = text.toLowerCase().match(/[a-z0-9']+/g) || [];
    const counts = new Map();
    const add = (t) => counts.set(t, (counts.get(t) || 0) + 1);
    words.forEach((w, i) => {
      add(w);
      if (i) add(`${words[i - 1]} ${w}`);
    });
    let norm = 0;
    const parts = [];
    for (const [term, n] of counts) {
      if (!Object.hasOwn(this.terms, term)) continue;
      const [weight, idf] = this.terms[term];
      const tf = 1 + Math.log(n);
      norm += (tf * idf) ** 2;
      parts.push([term, tf * weight]);
    }
    const scale = norm ? 1 / Math.sqrt(norm) : 0;
    let score = this.bias;
    for (const p of parts) score += p[1] *= scale;
    const probability = 1 / (1 + Math.exp(-score));
    return {
      probability,
      blocked: probability >= this.threshold,
      reasons: parts.filter((p) => p[1] > 0).sort((a, b) => b[1] - a[1]).slice(0, top),
    };
  }
}
