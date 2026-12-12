import { loadClient } from "./client.mjs";

const endpoint = "https://mcp.exa.ai/mcp";

// The hosted tools return text blocks. Only result headers identify sources.
// Links embedded in snippets or in a fetched page are not additional results.
function searchRows(text) {
  return text.split(/(?=^Title: [^\n]+\nURL: )/m).flatMap(block => {
    const header = /^Title: (.+)\nURL: (\S+)(?:\n|$)(?:Published: (.+)(?:\n|$))?/.exec(block);
    if (!header) return [];
    const [, title, url, age] = header;
    const description = block.split(/^(?:Highlights|Text):\s*/m)[1]?.trim().slice(0, 600) || null;
    return [{ title, url, age: age || null, description }];
  });
}

function fetchedPage(text, query) {
  const match = /^# (.+)\nURL: (\S+)\n(?:Published: (.+)\n)?\n([\s\S]+)$/.exec(text);
  if (!match || match[2] !== query || !match[4].trim()) return [];
  return [{ title: match[1], url: match[2], age: match[3] || null, raw_content: match[4].trim() }];
}

export async function exaRequest(query, count, fetchPage) {
  let sdk;
  try { sdk = loadClient(); } catch { return { code: "client_unavailable" }; }
  const client = new sdk.Client({ name: "web-access", version: "1.0.0" });
  const transport = new sdk.StreamableHTTPClientTransport(new URL(endpoint), {
    requestInit: { redirect: "error", credentials: "omit" },
  });
  try {
    await client.connect(transport, { timeout: 12_000 });
    const args = fetchPage
      ? { name: "web_fetch_exa", arguments: { urls: [query] } }
      : { name: "web_search_exa", arguments: {
          query, numResults: count, objective: "Prefer direct, authoritative sources. Respect all site and path restrictions.",
        } };
    const reply = await client.callTool(args, { timeout: 25_000 });
    const text = reply.content.filter(c => c.type === "text").map(c => c.text).join("\n").replace(/\r\n/g, "\n");
    if (reply.isError) return { code: /rate.limit|too many requests|\b429\b/i.test(text) ? "http_429" : "tool_error" };
    return { results: fetchPage ? fetchedPage(text, query) : searchRows(text) };
  } catch (error) {
    const code = error.code === 429 ? "http_429" :
      error.code === -32001 || error.name === "TimeoutError" ? "timeout" : "request_failed";
    return { code };
  } finally {
    await client.close();
  }
}
