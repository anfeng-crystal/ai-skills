import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';

const source = fileURLToPath(new URL('./search-aggregator.mjs', import.meta.url));

// Every fetch is replaced before loading the CLI; no real key or network is used.
function run(args, { responses = {}, env = {} } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'web search 测试 '));
  try {
    const script = path.join(root, 'search-aggregator.mjs');
    const preload = path.join(root, 'fetch-stub.mjs');
    const calls = path.join(root, 'calls.jsonl');
    fs.copyFileSync(source, script);
    fs.copyFileSync(new URL('./search-scope.mjs', import.meta.url), path.join(root, 'search-scope.mjs'));
    fs.mkdirSync(path.join(root, 'exa'));
    fs.copyFileSync(new URL('./exa/request.mjs', import.meta.url), path.join(root, 'exa/request.mjs'));
    fs.writeFileSync(path.join(root, 'exa/client.mjs'), `
      import fs from 'node:fs';
      const value = JSON.parse(process.env.TEST_RESPONSES).exa;
      function record(event) { fs.appendFileSync(process.env.TEST_CALLS, JSON.stringify(event) + '\\n'); }
      export function loadClient() {
        if (value?.unavailable) throw new Error('sensitive-error');
        return {
          StreamableHTTPClientTransport: class {
            constructor(url, options) {
              if (url.href !== 'https://mcp.exa.ai/mcp' || Object.keys(options).length !== 1 ||
                  JSON.stringify(options.requestInit) !== '{"redirect":"error","credentials":"omit"}') throw new Error('unexpected endpoint or config');
            }
          },
          Client: class {
            async connect() {}
            async callTool(args) {
              record(args);
              if (value?.timeout) throw Object.assign(new Error('sensitive-error'), {name:'TimeoutError'});
              return {isError: !!value?.error, content: [{type:'text',text: value?.body || ''}]};
            }
            async close() { record('closed'); }
          }
        };
      }
    `);
    fs.writeFileSync(preload, `
      import fs from 'node:fs';
      const responses = JSON.parse(process.env.TEST_RESPONSES);
      globalThis.fetch = async (url, options) => {
        const host = new URL(url).hostname;
        fs.appendFileSync(process.env.TEST_CALLS, JSON.stringify(host) + '\\n');
        if (!(host in responses)) throw new Error('Unexpected backend');
        if (host === 'api.tavily.com' && (
          options.headers.Authorization !== 'Bearer ' + process.env.TAVILY_API_KEY ||
          options.redirect !== 'error' || options.body.includes(process.env.TAVILY_API_KEY) ||
          String(url) !== 'https://api.tavily.com/search'
        )) throw new Error('Tavily credentials must stay in the authorization header');
        const value = responses[host];
        const status = value.status || 200;
        return { ok: status < 400, status, json: async () => value, text: async () => value.body ?? value };
      };
    `);
    fs.writeFileSync(path.join(root, 'brave-search.mjs'), `
      import fs from 'node:fs';
      fs.appendFileSync(process.env.TEST_CALLS, JSON.stringify('brave-stub') + '\\n');
      console.log(JSON.stringify({ results: [{ title: 'Brave result', url: 'https://example.com/brave' }] }));
    `);
    const result = spawnSync(process.execPath, ['--import', preload, script, ...args], {
      env: {
        ...process.env,
        BRAVE_SEARCH_API_KEY: '', TAVILY_API_KEY: '', GOOGLE_CSE_API_KEY: '',
        GOOGLE_CSE_ID: '', BING_API_KEY: '', SERPAPI_KEY: '',
        TEST_RESPONSES: JSON.stringify(responses), TEST_CALLS: calls, ...env,
      },
      encoding: 'utf8', timeout: 5000,
    });
    return {
      ...result,
      calls: fs.existsSync(calls) ? fs.readFileSync(calls, 'utf8').trim().split('\n').map(JSON.parse) : [],
    };
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('help exits without querying a backend', () => {
  const result = run(['--help']);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /Usage:/);
  assert.deepEqual(result.calls, []);
});

for (const args of [
  ['query', '--count'], ['query', '--count', '0'], ['query', '--count', '-1'],
  ['   ', '--json'], ['query', '--backend', '-h'], ['query', '--count', '1.5'], ['query', '--count', 'NaN'], ['query', '--backend'],
  ['query', '--backend', 'toString'], ['query', '--backend', '__proto__'],
  ['query', '--preset', 'invalid'], ['query', '--unknown'], ['query', 'unexpected'],
]) {
  test(`invalid arguments fail before requests: ${args.join(' ')}`, () => {
    const result = run(args);
    assert.equal(result.status, 1, result.stderr);
    assert.deepEqual(result.calls, []);
  });
}

test('successful structured results retain the existing output shape and stop fallback', () => {
  const result = run(['query', '--json', '--count', '1'], {
    env: { TAVILY_API_KEY: 'test-only' },
    responses: { 'api.tavily.com': { results: [
      { title: 'First', url: 'https://example.com/1', content: 'First summary' },
      { title: 'Second', url: 'https://example.com/2', content: 'Second summary' },
    ] } },
  });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout), {
    ok: true, source: 'tavily', results: { query: 'query', answer: null, results: [
      { title: 'First', url: 'https://example.com/1', description: 'First summary' },
    ] },
  });
  assert.deepEqual(result.calls, ['api.tavily.com']);
});

test('empty structured results continue to the next backend', () => {
  const result = run(['query', '--json'], {
    env: { TAVILY_API_KEY: 'test-only' },
    responses: {
      'api.tavily.com': { results: [] },
      exa: {body:'Title: Fallback\nURL: https://example.com/\nHighlights:\nFallback result'},
    },
  });
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(result.stdout).source, 'exa');
  assert.deepEqual(result.calls.map(c => c.name || c), ['api.tavily.com', 'web_search_exa', 'closed']);
});

test('explicit backend with empty results reports failure without expanding scope', () => {
  const result = run(['query', '--backend', 'tavily', '--json'], {
    env: { TAVILY_API_KEY: 'test-only' }, responses: { 'api.tavily.com': { results: [] } },
  });
  assert.equal(result.status, 2, result.stderr);
  assert.equal(JSON.parse(result.stdout).ok, false);
  assert.deepEqual(result.calls, ['api.tavily.com']);
});

test('Brave subprocess works from paths containing spaces and Unicode', () => {
  const result = run(['query', '--backend', 'brave', '--json'], { env: { BRAVE_SEARCH_API_KEY: 'test-only' } });
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(result.stdout).source, 'brave');
  assert.deepEqual(result.calls, ['brave-stub']);
});

test('results without usable URLs do not consume the count or displace a valid source', () => {
  const result = run(['query', '--backend', 'tavily', '--json', '--count', '1'], {
    env: { TAVILY_API_KEY: 'test-only' },
    responses: { 'api.tavily.com': { results: [
      { title: 'No URL' }, null, { url: 'javascript:void(0)' }, { url: '/relative' },
      { url: 'https://user:password@example.org/' }, { url: 'https://example.org/article', title: 'Source' },
    ] } },
  });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout).results.results, [{ url: 'https://example.org/article', title: 'Source' }]);
  assert.deepEqual(result.calls, ['api.tavily.com']);
});

test('explicit HTML backend preserves its original title and URL after skipping broken rows', () => {
  const result = run(['query', '--json', '--count', '1', '--backend', 'duckduckgo'], {
    env: { TAVILY_API_KEY: 'test-only' },
    responses: {
      'api.tavily.com': { results: [{ title: 'Unavailable', url: '' }] },
      'html.duckduckgo.com': `
        <a class="result__a" href="//duckduckgo.com/l/?uddg=javascript%3Aalert(1)">Skip me</a>
        <a class="result__a" href="/l/?rut=123">Broken</a>
        <a href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa%3Fq%3Da%252Bb%26y%3D2&amp;rut=456"
           rel="nofollow" class="other result__a"><b>Agent</b> Skills &amp; &#39;Tools&#39;</a>`,
    },
  });
  assert.equal(result.status, 0, result.stderr);
  const payload = JSON.parse(result.stdout);
  assert.equal(payload.source, 'duckduckgo');
  assert.deepEqual(payload.results.results, [
    { url: 'https://example.org/a?q=a%2Bb&y=2', title: "Agent Skills & 'Tools'", description: null, age: null },
  ]);
  assert.deepEqual(result.calls, ['html.duckduckgo.com']);
});

test('direct links keep their own parameters, even if they contain uddg', () => {
  const result = run(['query', '--backend', 'duckduckgo', '--json'], {
    responses: { 'html.duckduckgo.com': `
      <a href='/l/?uddg=https%3A%2F%2Fexample.org%2Fc' class='result__a'>Redirect</a>
      <a class="result__a" href="https://example.org/l/?uddg=abc&amp;b=2">A <b>title</b></a>` },
  });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout).results.results.map(r => [r.url, r.title]), [
    ['https://example.org/c', 'Redirect'], ['https://example.org/l/?uddg=abc&b=2', 'A title'],
  ]);
});

for (const [source, env, responses, code, calls] of [
  ['tavily', {}, {}, 'not_configured', []],
  ['bing', { BING_API_KEY: 'test-only' }, {}, 'retired', []],
  ['tavily', { TAVILY_API_KEY: 'test-only' }, { 'api.tavily.com': { status: 429, body: 'sensitive-error' } }, 'http_429', ['api.tavily.com']],
  ['tavily', { TAVILY_API_KEY: 'test-only' }, { 'api.tavily.com': { results: [{ url: 'bad' }] } }, 'no_usable_results', ['api.tavily.com']],
  ['duckduckgo', {}, { 'html.duckduckgo.com': { status: 202, body: '<div class="anomaly-modal__title">sensitive-error</div>' } }, 'challenge', ['html.duckduckgo.com']],
]) {
  test(`pinned ${source} reports ${code} without disclosing payloads or expanding scope`, () => {
    const result = run(['query', '--json', '--backend', source], { env, responses });
    assert.equal(result.status, 2, result.stderr);
    const payload = JSON.parse(result.stdout);
    assert.equal(payload.ok, false);
    assert.equal(payload.reason, source + '_failed');
    assert.deepEqual(payload.failures, [{ source, code }]);
    assert.deepEqual(result.calls, calls);
    assert.doesNotMatch(result.stdout + result.stderr, /test-only|sensitive-error/);
  });
}

for (const [source, env, host, payload, age] of [
  ['google_cse', { GOOGLE_CSE_API_KEY: 'test-only', GOOGLE_CSE_ID: 'example' },
    'customsearch.googleapis.com', { items: [{ title: 'Title', link: 'https://example.org', snippet: 'Text' }] }, null],
  ['serpapi', { SERPAPI_KEY: 'test-only' }, 'serpapi.com',
    { organic_results: [{ title: 'Title', link: 'https://example.org', snippet: 'Text', date: 'Yesterday' }] }, 'Yesterday'],
]) {
  test(`${source} preserves structured search fields`, () => {
    const result = run(['query', '--json', '--backend', source], { env, responses: { [host]: payload } });
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(JSON.parse(result.stdout), { ok: true, source, results: { query: 'query', results: [
      { title: 'Title', url: 'https://example.org', description: 'Text', age },
    ] } });
    assert.deepEqual(result.calls, [host]);
  });
}

test('the bundled Exa instructions and MIT notice match the pinned upstream bytes', () => {
  const upstream = JSON.parse(fs.readFileSync(new URL('../../../../upstream-sources.json', import.meta.url)))['exa-search'];
  for (const file of ['exa-search.md', 'LICENSE']) {
    const actual = fs.readFileSync(new URL('../references/exa/' + file, import.meta.url));
    assert.equal(createHash('sha256').update(actual).digest('hex'),
      upstream.sha256['skills/automation/web-access/references/exa/' + file]);
  }
  assert.equal(upstream.client, '@modelcontextprotocol/client@' +
    JSON.parse(fs.readFileSync(new URL('./exa/package.json', import.meta.url))).dependencies['@modelcontextprotocol/client']);
});

test('keyless search calls only anonymous Exa with literal query data and returns normalized rows', () => {
  const query = '中文 a=b $(echo test) "x" && echo test --config file';
  const result = run([query, '--json', '--count', '1'], {
    env: { EXA_API_KEY:'must-not-use', BING_API_KEY:'must-not-use', GOOGLE_CSE_API_KEY:'must-not-use', GOOGLE_CSE_ID:'unrelated' },
    responses: { exa: {body: 'Title: One\nURL: https://example.org/page\nPublished: 2026-12-12\nAuthor: N/A\nHighlights:\nA useful summary\n\nTitle: Two\nURL: https://example.org/other\nHighlights:\nOther'} },
  });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout), { ok:true, source:'exa', results: {query,results:[
    {title:'One',url:'https://example.org/page',age:'2026-12-12',description:'A useful summary'},
  ]}});
  assert.equal(result.calls[0].name, 'web_search_exa');
  assert.equal(result.calls[0].arguments.query, query);
  assert.equal(result.calls[0].arguments.numResults, 1);
  assert.ok(result.calls[0].arguments.objective);
  assert.equal(result.calls[1], 'closed');
  assert.equal(result.calls.length, 2);
  assert.doesNotMatch(JSON.stringify(result.calls) + result.stdout + result.stderr, /must-not-use|unrelated/);
});

test('silently relaxed site restrictions never count a mirror, wrong language or sibling path as a hit', () => {
  const query = 'Python asyncio 官方中文文档 site:docs.python.org/zh-cn/3/library/asyncio.html';
  const body = ['Note: site restriction removed.', 'Title: English\nURL: https://docs.python.org/3/library/asyncio.html',
    'Title: Mirror\nURL: https://docs.python.org.example.org/zh-cn/3/library/asyncio.html',
    'Title: Wrong page\nURL: https://docs.python.org/zh-cn/3/library/asyncio.html.bak',
    'Title: Other page\nURL: https://docs.python.org/zh-cn/3/library/asyncio-task.html',
    'Title: Trick\nURL: https://docs.python.org@elsewhere.org/zh-cn/3/library/asyncio.html',
  ].join('\n\n')+'\n';
  const result = run([query, '--json'], {responses: {exa:{body}}});
  assert.equal(result.status, 2, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout).failures, [{source:'exa',code:'no_site_match'}]);
  assert.deepEqual(result.calls.map(c => c.name || c), ['web_search_exa','closed']);
  assert.doesNotMatch(result.stdout, /\.bak|elsewhere|example\.org|asyncio-task/);
});

test('site checks apply to explicit API results before limiting, preserve subdomains and reject path lookalikes', () => {
  const result = run(['library SITE:example.org/guide -site:old.example.org', '--backend', 'tavily', '--json', '--count', '1'], {
    env:{TAVILY_API_KEY:'test-only'}, responses:{'api.tavily.com':{answer:'unverified full answer',results:[
      {url:'https://old.example.org/guide/item'}, {url:'https://example.org/guide-old/'},
      {url:'https://example.org/guide/../other'}, {url:'https://badexample.org/guide'},
      {url:'https://docs.example.org/guide/item?q=1'},
    ]}},
  });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout).results.results,[{url:'https://docs.example.org/guide/item?q=1'}]);
  assert.equal(JSON.parse(result.stdout).results.answer, null);
  assert.deepEqual(result.calls,['api.tavily.com']);
});

test('invalid structured rows fall through to Exa, skipping inactive sources silently', () => {
  const result = run(['query','--json'], {env:{TAVILY_API_KEY:'test-only'},responses:{
    'api.tavily.com':{results:[{url:'not-a-url'}]}, exa:{body:'Title: Official\nURL: https://example.org/\nHighlights:\nSummary'},
  }});
  assert.equal(result.status,0,result.stderr);
  assert.equal(JSON.parse(result.stdout).source,'exa');
  assert.deepEqual(result.calls.map(c => c.name || c), ['api.tavily.com','web_search_exa','closed']);
});

test('explicit Exa fetch keeps a single exact page, ignores result-style lines in its body and never searches', () => {
  const url = 'https://example.org/page';
  const body = 'Documentation\nTitle: Other\nURL: https://other.org/page';
  const result = run(['--fetch',url,'--json'],{env:{TAVILY_API_KEY:'test-only'},responses:{
    exa:{body:'# Page\nURL: '+url+'\nPublished: 2026-12-12\n\n'+body},
  }});
  assert.equal(result.status,0,result.stderr);
  assert.deepEqual(JSON.parse(result.stdout).results.results,[{title:'Page',url,age:'2026-12-12',raw_content:body}]);
  assert.deepEqual(result.calls,[{name:'web_fetch_exa',arguments:{urls:[url]}},'closed']);
});

test('fetch rejects missing content or a changed destination', () => {
  for (const body of ['# Missing\nURL: https://example.org/page\n\n', '# Redirect\nURL: https://elsewhere.org/\n\nNot requested']) {
    const result = run(['--fetch','https://example.org/page','--json'],{responses:{exa:{body}}});
    assert.equal(result.status,2);
    assert.deepEqual(JSON.parse(result.stdout).failures,[{source:'exa',code:'no_usable_results'}]);
    assert.equal(result.calls.length,2);
  }
});

for (const [response, code] of [
  [{unavailable:true},'client_unavailable'], [{timeout:true},'timeout'],
  [{error:true,body:'sensitive-error 429'},'http_429'], [{error:true,body:'sensitive-error'},'tool_error'],
  [{body:'No results. URL: https://example.org/\n'},'no_usable_results'],
]) {
  test('default misses report only the attempted Exa source: '+code, () => {
    const result = run(['query','--json'],{responses:{exa:response}});
    assert.equal(result.status,2);
    assert.deepEqual(JSON.parse(result.stdout).failures,[{source:'exa',code}]);
    assert.deepEqual(result.calls.map(c => c.name || c),response.unavailable ? [] : ['web_search_exa','closed']);
    assert.doesNotMatch(result.stdout+result.stderr,/sensitive-error|not_configured/);
  });
}

test('queries or fetches with obvious private data, ambiguous limits, or mixed backends stay local', () => {
  for (const args of [
    ['site:intranet plans'], ['site:foo.local data'], ['query site:'], ['search https://127.1/x'],
    ['login http://user:sensitive-error@example.org/'], ['authorization: Bearer sensitive-error'],
    ['https://example.org/?api_key=sensitive-error'], ['localhost:3000'], ['http://internal-dashboard'],
    ['--fetch','https://192.168.0.1/'], ['--fetch','http://[::1]/'], ['--fetch','file:///tmp/read'],
    ['--fetch','https://example.org/doc?sig=sensitive-error'], ['--fetch','https://example.org/#sensitive-error'],
    ['--fetch','https://example.org/','--count','2'], ['--fetch','https://example.org/','--backend','tavily'],
  ]) {
    const result = run([...args,'--json'],{env:{TAVILY_API_KEY:'test-only'}});
    assert.equal(result.status,1,result.stderr);
    assert.deepEqual(result.calls,[]);
    assert.doesNotMatch(result.stdout+result.stderr,/sensitive-error|test-only/);
  }
});
