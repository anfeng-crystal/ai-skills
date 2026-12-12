import { isIP } from "node:net";

function publicLink(value) {
  if (typeof value !== "string" || !/^https?:\/\//i.test(value.trim())) return null;
  let url;
  try { url = new URL(value); } catch { return null; }
  const host = url.hostname.replace(/\.$/, "");
  if (!host.includes(".") || isIP(host) || host.startsWith("[") ||
      /\.(?:localhost|local|internal|intranet|corp|lan|home|private|onion|arpa)$/i.test(host) ||
      url.username || url.password) return null;
  return url;
}

function matchesSite(url, site) {
  const host = url.hostname.replace(/\.$/, "");
  const domain = site.hostname.replace(/\.$/, "");
  if (host !== domain && !host.endsWith("." + domain)) return false;
  if (site.port && url.port !== site.port) return false;
  const path = site.pathname;
  if (url.pathname === path) return true;
  if (/\.[a-z0-9]+$/i.test(path)) return false;
  return url.pathname.startsWith(path.endsWith("/") ? path : path + "/");
}

// Public search cannot establish whether arbitrary prose or a public DNS name is confidential.
// Reject obvious secrets and private addresses locally, before resolving a provider or installing the SDK.
export function searchScope(query, fetchPage) {
  const reject = () => { throw new Error("Use only public, non-sensitive queries and URLs."); };
  if (/(?:password|passwd|api[_-]?key|token|secret|cookie|authorization|session(?:id)?|signature|x-amz-credential|[?&](?:key|sig))\s*[:=]|\bbearer\s+\S{12,}/i.test(query)) reject();
  if (/\b(?:localhost|[\w.-]+\.(?:local|internal|intranet|corp|lan|private))\b|\b(?:\d{1,3}\.){3}\d{1,3}\b|\bfile:\/\//i.test(query)) reject();
  for (const [value] of query.matchAll(/https?:\/\/[^\s"'<>]+/gi)) {
    if (!publicLink(value)) reject();
  }
  if (fetchPage) {
    const url = publicLink(query);
    if (!url || url.search || url.hash || url.port || /\s/.test(query)) reject();
    return { query: url.href, matches: value => value === url.href };
  }

  const include = [], exclude = [];
  for (const [, sign, value] of query.matchAll(/(?:^|[\s(])(-?)site:\s*["']?([^\s)"']*)/gi)) {
    const site = publicLink(/^https?:\/\//i.test(value) ? value : "https://" + value);
    if (!site || site.search || site.hash || site.hostname.includes("*")) reject();
    (sign ? exclude : include).push(site);
  }
  return {
    query,
    restricted: include.length + exclude.length > 0,
    matches(value) {
      const url = publicLink(value);
      return url && (!include.length || include.some(site => matchesSite(url, site))) &&
        !exclude.some(site => matchesSite(url, site));
    },
  };
}
