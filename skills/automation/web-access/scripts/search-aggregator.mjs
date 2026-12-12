#!/usr/bin/env node
/**
 * 搜索聚合器：按优先级轮询多个搜索后端，返回第一个成功的结果。
 * 先尝试环境中已配置的 Brave、Tavily、SerpAPI。免密钥搜索与显式取文走 Exa。
 * 用法：node scripts/search-aggregator.mjs "query" [--count 5] [--json] [--preset small]
 */

import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { searchScope } from "./search-scope.mjs";

const DEFAULT_COUNT = 5;
const TIMEOUT_MS = 8000;
const PRESET_MAP = { small: 3, medium: 5, large: 10, extra: 20 };
const USAGE = "Usage: search-aggregator.mjs <query> [--count N] [--json] [--preset small|medium|large|extra] [--backend exa|brave|tavily|google_cse|serpapi|duckduckgo] [--help]\n       search-aggregator.mjs --fetch <public-url> [--backend exa] [--json]";

function log(s) { if (process.env.WEB_ACCESS_QUIET !== "1") console.error(`[search] ${s}`); }

function parseArgs(argv) {
  const parsed = { query: "", count: DEFAULT_COUNT, json: false, backend: null, help: false };
  for (let i = 0; i < argv.length; i++) {
    const t = argv[i];
    if (["--count", "--backend", "--preset"].includes(t) &&
        (!argv[i + 1] || argv[i + 1].startsWith("--"))) {
      throw new Error(`Missing value for ${t}.`);
    }
    if (t === "--help" || t === "-h") parsed.help = true;
    else if (t === "--count") parsed.count = Number(argv[++i]);
    else if (t === "--json") parsed.json = true;
    else if (t === "--fetch") parsed.fetchPage = true;
    else if (t === "--backend") parsed.backend = argv[++i];
    else if (t === "--preset") {
      const preset = argv[++i];
      if (!Object.hasOwn(PRESET_MAP, preset)) throw new Error(`Unknown preset: ${preset}.`);
      parsed.count = PRESET_MAP[preset];
    }
    else if (!t.startsWith("-") && !parsed.query) parsed.query = t;
    else throw new Error(`Unknown argument: ${t}`);
  }
  if (!Number.isSafeInteger(parsed.count) || parsed.count <= 0) {
    throw new Error("--count must be a positive integer.");
  }
  if (parsed.fetchPage) {
    if ((parsed.backend && parsed.backend !== "exa") || argv.includes("--count") || argv.includes("--preset")) {
      throw new Error("--fetch only accepts a public URL, --backend exa and --json.");
    }
    parsed.backend = "exa";
  }
  return parsed;
}

function parseUrl(value, base) {
  try { return new URL(value, base); } catch { return null; }
}

function hits(rows, project) {
  return Array.isArray(rows) ? rows.filter(Boolean).map(project) : [];
}

async function exaSearch(query, count, fetchPage) {
  const { exaRequest } = await import("./exa/request.mjs");
  return exaRequest(query, count, fetchPage);
}

function braveSearch(query, count) {
  if (!process.env.BRAVE_SEARCH_API_KEY) return { code: "not_configured" };
  try {
    const out = execFileSync(process.execPath, [
      fileURLToPath(new URL("./brave-search.mjs", import.meta.url)),
      query, "--count", String(count), "--json"
    ], { encoding: "utf-8", stdio: "pipe", timeout: TIMEOUT_MS, env: { ...process.env, WEB_ACCESS_QUIET: "1" } });
    const data = JSON.parse(out);
    return { results: hits(data.results, r => ({
      title: r.title, url: r.url, description: r.description, age: r.age,
    })) };
  } catch (error) {
    const status = error.status === 4 && /Brave Search API error: HTTP (\d{3})/.exec(error.stderr)?.[1];
    return { code: status ? `http_${status}` : "request_failed" };
  }
}

async function jsonSearch(url, options, normalize) {
  const response = await fetch(url, { ...options, redirect: "error", signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!response.ok) return { code: `http_${response.status}` };
  return normalize(await response.json());
}

function tavilySearch(query, count) {
  const key = process.env.TAVILY_API_KEY;
  if (!key) return { code: "not_configured" };
  return jsonSearch("https://api.tavily.com/search", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
    body: JSON.stringify({ query, max_results: count, search_depth: "basic", include_answer: false }),
  }, data => ({
    answer: data.answer || null,
    results: hits(data.results, r => ({
      title: r.title, url: r.url, description: r.content, score: r.score, raw_content: r.raw_content,
    })),
  }));
}

function googleCse(query, count) {
  const key = process.env.GOOGLE_CSE_API_KEY;
  const cx = process.env.GOOGLE_CSE_ID;
  if (!key || !cx) return { code: "not_configured" };
  const url = `https://customsearch.googleapis.com/customsearch/v1?key=${encodeURIComponent(key)}&cx=${encodeURIComponent(cx)}&q=${encodeURIComponent(query)}&num=${count}`;
  return jsonSearch(url, {}, data => ({
    results: hits(data.items, r => ({ title: r.title, url: r.link, description: r.snippet, age: null })),
  }));
}

function serpApi(query, count) {
  const key = process.env.SERPAPI_KEY;
  if (!key) return { code: "not_configured" };
  const url = `https://serpapi.com/search?api_key=${encodeURIComponent(key)}&engine=google&q=${encodeURIComponent(query)}&num=${count}`;
  return jsonSearch(url, {}, data => ({
    results: hits(data.organic_results, r => ({ title: r.title, url: r.link, description: r.snippet, age: r.date })),
  }));
}

function decodeHtml(text) {
  const named = { amp: "&", quot: '"', apos: "'", lt: "<", gt: ">", nbsp: " " };
  return text.replace(/&(amp|quot|apos|lt|gt|nbsp|#\d+|#x[\da-fA-F]+);/g, (original, entity) => {
    if (Object.hasOwn(named, entity)) return named[entity];
    const point = Number(entity.slice(1).replace(/^x/, "0x"));
    return point > 0 && point <= 0x10ffff ? String.fromCodePoint(point) : original;
  });
}

function duckSource(href) {
  // Decode only DuckDuckGo's own /l/ wrapper. Preserve the destination's query encoding.
  const url = parseUrl(href, "https://html.duckduckgo.com");
  if (!url || url.username || url.password || !["http:", "https:"].includes(url.protocol)) return null;
  if (/^(?:html\.|www\.)?duckduckgo\.com$/.test(url.hostname) && /^\/l\/?$/.test(url.pathname)) {
    return url.searchParams.get("uddg");
  }
  return href.startsWith("//") ? "https:" + href : href;
}

async function duckDuckGo(query) {
  const res = await fetch(`https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`, {
    signal: AbortSignal.timeout(TIMEOUT_MS),
    headers: { "User-Agent": "Mozilla/5.0" },
  });
  if (!res.ok) return { code: `http_${res.status}` };
  const html = await res.text();
  if (html.includes("anomaly-modal__title")) return { code: "challenge" };
  const results = [];
  for (const [, attrs, body] of html.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/gi)) {
    const classes = /\sclass\s*=\s*(["'])(.*?)\1/i.exec(attrs)?.[2];
    if (!classes?.split(/\s+/).includes("result__a")) continue;
    const href = /\shref\s*=\s*(["'])(.*?)\1/i.exec(attrs)?.[2];
    const url = href && duckSource(decodeHtml(href));
    if (!url) continue;
    const title = decodeHtml(body.replace(/<[^>]*>/g, "")).replace(/\s+/g, " ").trim();
    results.push({ title, url, description: null, age: null });
  }
  return { results };
}

async function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (error) {
    console.error(error.message);
    console.error(USAGE);
    process.exit(1);
  }
  if (opts.help) {
    console.log(USAGE);
    return;
  }
  if (!opts.query.trim()) {
    console.error(USAGE);
    process.exit(1);
  }

  const backendMap = {
    brave: braveSearch, tavily: tavilySearch, google_cse: googleCse,
    bing: () => ({ code: "retired" }), serpapi: serpApi, duckduckgo: duckDuckGo, exa: exaSearch,
  };
  if (opts.backend && !Object.hasOwn(backendMap, opts.backend)) {
    console.error(`Unknown backend: ${opts.backend}. Available: ${Object.keys(backendMap).join(", ")}`);
    process.exit(1);
  }

  let scope;
  try {
    scope = searchScope(opts.query, opts.fetchPage);
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
  const failures = [];
  const sources = opts.backend ? [opts.backend] : ["brave", "tavily", "serpapi", "exa"];
  for (const source of sources) {
    let data;
    try {
      data = await backendMap[source](scope.query, opts.count, opts.fetchPage);
      if (!opts.backend && data.code === "not_configured") continue;
      if (data.results?.length) {
        // Some providers silently broaden site: searches. Validate before counting hits.
        data.results = data.results.filter(row => scope.matches(row.url)).slice(0, opts.count)
          .map(row => ({ ...row, url: row.url.trim() }));
        if (scope.restricted && !data.results.length) data.code = "no_site_match";
        if (scope.restricted && data.answer) data.answer = null;
      }
    } catch (error) {
      // Request URLs and provider error bodies can contain credentials.
      data = { code: error.name === "TimeoutError" ? "timeout" : "request_failed" };
    }
    if (!data.results?.length) {
      failures.push({ source, code: data.code || "no_usable_results" });
      continue;
    }
    const results = { query: opts.query, ...data };
    if (opts.json) console.log(JSON.stringify({ ok: true, source, results }, null, 2));
    else {
      console.log(`source=${source}`);
      console.log(JSON.stringify(results, null, 2));
    }
    return;
  }

  const fail = { ok: false, reason: opts.backend ? `${opts.backend}_failed` : "all_backends_failed", query: opts.query, failures };
  console.log(opts.json ? JSON.stringify(fail, null, 2) : `Failed: ${fail.reason} (${failures.map(f => f.source + "=" + f.code).join(", ")})`);
  process.exit(2);
}

main().catch(e => { log(`Fatal: ${e.message}`); process.exit(2); });
