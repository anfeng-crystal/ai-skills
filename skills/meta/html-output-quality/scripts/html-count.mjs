const SPACE = /[\t\n\f\r ]/;
const TEXT_ELEMENTS = new Set(['script', 'style', 'title', 'textarea', 'xmp', 'iframe', 'noembed', 'noframes', 'noscript']);

// Count extraction needs token boundaries, not a browser or a DOM tree. Keep
// raw text and quoted attribute values opaque so examples cannot declare counts.
function tagEnd(html, start) {
  let quote = null;
  for (let i = start; i < html.length; i += 1) {
    const char = html[i];
    if (quote) {
      if (char === quote) quote = null;
    } else if (char === '"' || char === "'") quote = char;
    else if (char === '>') return i;
  }
  return -1;
}

function readAttributes(html, start, end, metadata) {
  let i = start;
  while (i < end) {
    while (i < end && (SPACE.test(html[i]) || html[i] === '/')) i += 1;
    const nameStart = i;
    while (i < end && !SPACE.test(html[i]) && !'/=>'.includes(html[i])) i += 1;
    const name = html.slice(nameStart, i).toLowerCase();
    if (i === nameStart) { i += 1; continue; }
    while (i < end && SPACE.test(html[i])) i += 1;
    if (html[i] !== '=') continue;
    i += 1;
    while (i < end && SPACE.test(html[i])) i += 1;
    let value;
    if (html[i] === '"' || html[i] === "'") {
      const quote = html[i++];
      const valueStart = i;
      while (i < end && html[i] !== quote) i += 1;
      value = html.slice(valueStart, i);
      i += 1;
    } else {
      const valueStart = i;
      while (i < end && !SPACE.test(html[i])) i += 1;
      value = html.slice(valueStart, i);
    }
    // Preserve the established first valid numeric declaration in source order,
    // including when an earlier count has an unsupported value.
    if (metadata.count === null && (name === 'data-source-count' || name === 'data-record-count') && /^\d+$/.test(value)) {
      metadata.count = Number.parseInt(value, 10);
    }
    if (name === 'data-source' && value.trim()) metadata.source = true;
    if (name === 'data-generated-at' && value.trim()) metadata.generated = true;
    if (name === 'role' && value.trim().toLowerCase() === 'main') metadata.main = true;
  }
}

export function readReportMetadata(html) {
  const metadata = { count: null, source: false, generated: false, main: false, title: false };
  const text = [];
  let i = 0;
  while (i < html.length) {
    const next = html.indexOf('<', i);
    text.push(html.slice(i, next < 0 ? html.length : next));
    if (next < 0) break;
    i = next;
    if (html.startsWith('<!--', i)) {
      const end = html.indexOf('-->', i + 4);
      if (end === -1) break;
      i = end + 3;
      continue;
    }
    if (html[i + 1] === '!' || html[i + 1] === '?') {
      const end = html.indexOf('>', i + 2);
      if (end === -1) break;
      i = end + 1;
      continue;
    }
    const tag = /^<(\/?)([a-z][^\t\n\f\r />]*)/i.exec(html.slice(i));
    if (!tag) { i += 1; continue; }
    const start = i + tag[0].length;
    const end = tagEnd(html, start);
    if (end === -1) break;
    i = end + 1;
    if (tag[1]) continue;
    readAttributes(html, start, end, metadata);
    const name = tag[2].toLowerCase();
    if (name === 'main') metadata.main = true;
    if (name === 'plaintext') break;
    if (TEXT_ELEMENTS.has(name)) {
      // HTML text elements close only on the same tag name with a delimiter.
      // A slash on their start tag does not make them HTML void elements.
      const close = new RegExp(`</${name}(?=[\\t\\n\\f\\r />])`, 'gi');
      close.lastIndex = i;
      const match = close.exec(html);
      if (!match) break;
      if (name === 'title' && html.slice(i, match.index).replace(/&nbsp;/gi, ' ').trim()) metadata.title = true;
      const closeEnd = tagEnd(html, close.lastIndex);
      if (closeEnd === -1) break;
      i = closeEnd + 1;
    }
  }
  // Only real text nodes may provide an alternative to the metadata attributes.
  const labels = text.join(' ').replace(/&nbsp;/gi, ' ');
  metadata.source ||= /(?:来源|\bsource)\s*[:：]\s*\S/i.test(labels);
  metadata.generated ||= /(?:生成时间|\bgenerated(?:\s+at)?)(?:\s*[:：]\s*|\s+)\S/i.test(labels);
  return metadata;
}

export function readHtmlDeclaredCount(html) {
  return readReportMetadata(html).count;
}
