// Exercise the actual two launch blocks with controlled browser lifecycle and a protected landing tab.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {spawnSync} from 'node:child_process';
import {join} from 'node:path';
import {test} from 'node:test';
const base=fileURLToPath(new URL('../scripts/',import.meta.url));
const menu=readFileSync(join(base,'kingdee-menu.mjs'),'utf8');
const native=readFileSync(join(base,'kingdee_dev/native.mjs'),'utf8');
const AsyncFunction=Object.getPrototypeOf(async()=>{}).constructor;
const nav=menu.slice(menu.indexOf('const task = input.taskSpaceId'),menu.indexOf('    if (mode === "refresh")'));
const startup=native.slice(native.indexOf('const apiAdmin ='),native.indexOf('const deadline ='));
const action=native.slice(native.indexOf('try {\n    if (!isolated) page'),native.indexOf('    const portalId = flowHomeOperation'));
const cleanup=native.slice(native.lastIndexOf('} finally {'));
const runMenu=new AsyncFunction('createTaskSpace','useTaskSpace','input','form',nav+' return {page,complete}; } catch(e){throw e}');
const menuError=menu.slice(menu.lastIndexOf('} catch (error) {'));
const menuFail=new AsyncFunction('createTaskSpace','useTaskSpace','input','form','BrowserSessionRequired','console','process',nav+menuError);
const runNative=new AsyncFunction('createTaskSpace','useTaskSpace','input','isolated','mode','step',startup+action+'\n return page;\n'+cleanup);
function context(reject=false) {
 const calls=[];const page={label:'p2',close:async()=>calls.push('close-page')};
 const space={
   page(){assert.fail('cannot use reserved extension tab')},
   newPage:async()=>{calls.push('new-blank');if(reject)throw Error('no-page');return page},
   finish:async opts=>{assert.deepEqual(opts,{keep:[]});calls.push('finish-owned')}
 };
 const create=async n=>{calls.push('create');assert.match(n,/DEV/);return space};
 const use=async id=>{assert.equal(id,15);calls.push('use');return space};
 return {create,use,calls,page};
}
const input={environment:'dev'};
test('menu always opens a blank tab, no protected p1',async()=>{
 const {create,calls,page}=context();
 assert.equal((await runMenu(create,null,input,{code:'fixture'})).page,page);
 assert.deepEqual(calls,['create','new-blank']);
});
test('failed menu tab allocation releases only its own space',async()=>{
 const {create,calls}=context(true);
 const proc={};
 await menuFail(create,null,input,{code:'fixture'},class extends Error {},{error(){}},proc);
 assert.equal(proc.exitCode,1);
 assert.deepEqual(calls,['create','new-blank','finish-owned']);
});
test('shared menu closes its own tab for refresh and keeps the destination for open',async()=>{
 const {create,use,calls,page}=context();
 const shared={...input,taskSpaceId:15};
 const first=await runMenu(create,use,shared,{code:'fixture'});
 assert.equal(first.page,page);
 await first.complete();
 assert.deepEqual(calls,['use','new-blank','close-page']);
 const second=await runMenu(create,use,shared,{code:'fixture'});
 await second.complete(second.page);
 assert.deepEqual(calls,['use','new-blank','close-page','use','new-blank']);
});
test('shared menu allocation failure leaves the caller space intact',async()=>{
 const {create,use,calls}=context(true);
 const proc={};
 await menuFail(create,use,{...input,taskSpaceId:15},{code:'fixture'},class extends Error {},{error(){}},proc);
 assert.equal(proc.exitCode,1);
 assert.deepEqual(calls,['use','new-blank']);
});
test('fresh CLI closes only the space it created',async()=>{
 const {create,use,calls,page}=context();
 assert.equal(await runNative(create,use,input,null,'metadata-session'),page);
 assert.deepEqual(calls,['create','new-blank','finish-owned']);
});
test('shared space closes only its own page',async()=>{
 const {create,use,calls,page}=context();
 assert.equal(await runNative(create,use,{...input,taskSpaceId:15},null,'api-app'),page);
 assert.deepEqual(calls,['use','new-blank','close-page']);
});
test('other native commands reuse the delegated tab scope without taking ownership',async()=>{
 for (const mode of ['bill-session','metadata-export','service-flow-check']) {
  const {create,use,calls,page}=context();
  assert.equal(await runNative(create,use,{...input,taskSpaceId:15},null,mode),page);
  assert.deepEqual(calls,['use','new-blank','close-page']);
 }
});
test('shared allocation failure never cleans other tabs or masks the failure',async()=>{
 const {create,use,calls}=context(true);
 await assert.rejects(runNative(create,use,{...input,taskSpaceId:15},null,'api-catalog'),/no-page/);
 assert.deepEqual(calls,['use','new-blank']);
});
test('a missing shared space is not replaced or claimed',async()=>{
 const {create,calls}=context();
 await assert.rejects(runNative(create,async()=>{throw Error('missing')},{...input,taskSpaceId:15},null,'api-app'),/missing/);
 assert.deepEqual(calls,[]);
});
test('isolated browser keeps original path',async()=>{
 const {create,use,calls,page}=context();
 const isolated={page,close:async()=>calls.push('isolated-close')};
 assert.equal(await runNative(create,use,input,isolated,'service-flow-check',()=>{}),page);
 assert.deepEqual(calls,['isolated-close']);
});

test('the isolated browser refuses desktop Chrome in a restricted macOS shell', {skip:process.platform !== 'darwin'}, () => {
  const file = join(base, 'kingdee_dev/isolated_flow_browser.mjs');
  const run = spawnSync(process.execPath, ['--input-type=module', '-e',
    "const {openFlowBrowser} = await import(process.argv[1]); await openFlowBrowser('https://example.invalid')", pathToFileURL(file).href],
    {encoding:'utf8',env:{CODEX_SANDBOX:'seatbelt',KINGDEE_PLAYWRIGHT_CHANNEL:'chrome',KINGDEE_PLAYWRIGHT_ROOT:base}});
  assert.equal(run.status,1);
  assert.equal(run.stdout.trim(),'DEVCLI {"step":"isolated-browser-restricted"}');
  assert.match(run.stderr,/Chrome/);
});
