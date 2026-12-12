/** Run only this skill's documented page example. The host and read-only service are simulated. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const doc = readFileSync(new URL('../../references/server-and-extend.md', import.meta.url), 'utf8');
const example = doc.split('### 异步联动')[1]?.split('```javascript')[1]?.split('```')[0];
assert.ok(example, '缺少页面联动示例');
const source = example + '\nfunction renderPreview(page, state) { page.events.push(state); }\nexport {didMount, willUnmount};';
const sample = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

function page() {
  const handlers = [];
  const requests = [];
  const events = [];
  const context = {
    events,
    $(field) {
      assert.equal(field, 'query_code');
      return { onValueChange: callback => handlers.push(callback) };
    },
    fetchData(method, args) {
      assert.equal(method, 'getPreview');
      if (args.code === 'throw') throw new Error('service details');
      return new Promise((resolve, reject) => requests.push({ args, resolve, reject }));
    },
  };
  const mount = () => sample.didMount.call(context);
  mount();
  return {
    events, requests, handlers, mount,
    close: () => sample.willUnmount.call(context),
    change: newValue => handlers.at(-1)({ newValue }),
  };
}

test('only the most recent request may finish, even when the input goes A/B/A', async () => {
  const p = page();
  const promises = ['A', 'B', 'A'].map(p.change);
  assert.deepEqual(p.requests.map(r => r.args), [{ code: 'A' }, { code: 'B' }, { code: 'A' }]);
  p.requests[2].resolve({ text: 'new' });
  await promises[2];
  p.requests[1].reject(new Error('stale'));
  p.requests[0].resolve({ text: 'old' });
  await Promise.all(promises);
  assert.deepEqual(p.events, [{ status: 'loading' }, { status: 'loading' }, { status: 'loading' },
                              { status: 'ready', text: 'new' }]);
});

test('an earlier result cannot end the loading state of the active request', async () => {
  const p = page();
  const old = p.change('A');
  const current = p.change('B');
  p.requests[0].resolve({ text: 'old' });
  await old;
  assert.equal(p.events.at(-1).status, 'loading');
  p.requests[1].reject(new Error('internal details'));
  await current;
  assert.deepEqual(p.events.at(-1), { status: 'error' });
});

test('clearing invalidates pending work without starting another request, zero is a value', async () => {
  for (const blank of ['', null, undefined]) {
    const p = page();
    const first = p.change(0);
    p.change(blank);
    assert.deepEqual(p.requests.map(r => r.args), [{ code: 0 }]);
    p.requests[0].resolve({ text: 'too late' });
    await first;
    assert.deepEqual(p.events, [{ status: 'loading' }, { status: 'empty' }]);
  }
});

test('repeat mount, close and re-entry never revive old callbacks', async () => {
  const p = page();
  p.mount();
  assert.equal(p.handlers.length, 1);
  const old = p.change('A');
  p.close();
  p.close();
  p.mount();
  p.handlers[0]({ newValue: 'late' });
  const next = p.change('B');
  p.requests[0].resolve({ text: 'old' });
  await old;
  assert.equal(p.requests.length, 2);
  assert.equal(p.events.at(-1).status, 'loading');
  p.close();
  p.requests[1].reject(new Error('late'));
  await next;
  assert.equal(p.events.length, 2);
});

test('two instances and error paths stay independent', async () => {
  const a = page(), b = page();
  const pending = [a.change('A'), b.change('B')];
  a.requests[0].resolve({ text: '' });
  b.requests[0].resolve(null);
  await Promise.all(pending);
  assert.deepEqual(a.events.at(-1), { status: 'ready', text: '' });
  assert.deepEqual(b.events.at(-1), { status: 'error' });
  await b.change('throw');
  assert.deepEqual(b.events.at(-1), { status: 'error' });
  assert.equal(a.events.length, 2);
});
