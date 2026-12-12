import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { buildTitle } from "./title-core.mjs";
import { formatTitle, shouldSkipRename } from "./antigravity-title.mjs";

const created = "2026-12-31T16:01:00Z";
const title = "0101 | 修复 | 采购回写异常";
const root = { id: "current", metadata: { rootConversationId: "current", createTime: created } };

function fixture(t) {
	const dir = mkdtempSync(path.join(os.tmpdir(), "title adapter "));
	t.after(() => rmSync(dir, { recursive: true, force: true }));
	const env = { ...process.env, XDG_STATE_HOME: dir, HOME: dir, USERPROFILE: dir, LOCALAPPDATA: dir };
	const invoke = (script, args, input, extra) => {
		const file = fileURLToPath(new URL("./" + script, import.meta.url));
		const result = spawnSync(process.execPath, [...args.before, file, ...args.after], {
			env: { ...env, ...extra }, input, encoding: "utf8", timeout: 8000,
		});
		assert.equal(result.status, 0, result.stderr);
		assert.doesNotMatch(result.stdout + result.stderr, /SENSITIVE_/u);
		return JSON.parse(result.stdout);
	};
	const hook = data => invoke("title-core.mjs", { before: [], after: [] },
		JSON.stringify({ session_id: "offline", ...data }));
	return { dir, invoke, hook };
}

test("both CLI entry points run from an installed Skill directory link", t => {
	const { dir } = fixture(t);
	const installed = path.join(dir, "conversation-title");
	symlinkSync(fileURLToPath(new URL("../", import.meta.url)), installed, process.platform === "win32" ? "junction" : "dir");
	for (const script of ["title-core.mjs", "antigravity-title.mjs"]) {
		const entry = path.join(installed, "scripts", script);
		const result = spawnSync(process.execPath, [entry, "--self-test"], { encoding: "utf8", timeout: 8000 });
		assert.equal(result.status, 0, result.stderr);
		assert.equal(result.stdout.trim(), "ok", script);
	}
});

test("a title needs a known creation time and a single, nonempty topic", () => {
	assert.equal(buildTitle("请修复采购回写异常", created), title);
	for (const time of [undefined, null, "", "not-a-date"]) assert.equal(buildTitle("请修复采购回写异常", time), null);
	assert.equal(buildTitle("请修复采购｜回写异常", created), null);
	assert.equal(buildTitle("[file bug.txt] 请研究发票匹配规则", created), "0101 | 研究 | 发票匹配规则");
	assert.equal(buildTitle("请调研后实现合同导出", created), "0101 | 功能 | 合同导出");
});

test("Claude preserves a custom title assigned between startup and submission", t => {
	const { hook } = fixture(t);
	hook({ hook_event_name: "SessionStart", source: "startup" });
	const request = { hook_event_name: "UserPromptSubmit", prompt: "请修复采购回写异常" };
	assert.deepEqual(hook({ ...request, session_title: "已由用户命名" }), {});
	assert.deepEqual(hook(request), {});
});

test("Claude skips attachments, subagents and manual naming, then consumes a valid startup once", t => {
	const { hook } = fixture(t);
	const submit = (prompt, extra) => hook({ hook_event_name: "UserPromptSubmit", prompt, ...extra });
	hook({ hook_event_name: "SessionStart", source: "startup" });
	assert.deepEqual(submit("[file bug.txt]"), {});
	assert.deepEqual(submit("请修复采购回写异常", { agent_id: "child" }), {});
	assert.deepEqual(submit("/rename 优化页面性能"), {});
	const actual = submit("请修复采购回写异常");
	assert.match(actual.hookSpecificOutput.sessionTitle, /^\d{4} \| 修复 \| 采购回写异常$/u);
	assert.deepEqual(submit("新增发票导出"), {});
	hook({ hook_event_name: "SessionStart", source: "resume" });
	assert.deepEqual(submit("新增发票导出"), {});
});

test("Antigravity validates the topic, existing title and root even for explicit renames", () => {
	assert.equal(formatTitle({ createTime: created, type: "修复", topic: "采购回写异常。" }), title);
	for (const topic of ["上游|报错", "上游｜报错", "上传🚀", "修复", "问题讨论"]) {
		assert.equal(formatTitle({ createTime: created, type: "修复", topic }), null, topic);
	}
	assert.ok(shouldSkipRename({ ...root, annotations: { title: "手写标题" } }));
	assert.equal(shouldSkipRename({ ...root, annotations: { title: "手写标题" } }, { force: true }), null);
	assert.ok(shouldSkipRename({ id: "child", metadata: { rootConversationId: "current" } }, { force: true }));
	assert.ok(shouldSkipRename({ metadata: root.metadata }, { force: true }));
});

// Run the actual CLI, substituting only the host's transport with a deterministic service.
function service(t) {
	const { dir, invoke } = fixture(t);
	const events = path.join(dir, "events.jsonl");
	const shim = path.join(dir, "transport.mjs");
	writeFileSync(shim, `import fs from "node:fs";
const current = JSON.parse(process.env.FIXTURE);
globalThis.fetch = async (url, init) => {
  const method = String(url).split("/").at(-1);
  fs.appendFileSync(${JSON.stringify(events)}, JSON.stringify({method, body:JSON.parse(init.body), redirect:init.redirect})+"\\n");
  if (process.env.FAULT === "http") return new Response("SENSITIVE_RESPONSE", { status: 500 });
  if (method === "GetConversation") return Response.json(current);
  if (process.env.FAULT === "empty") return Response.json({});
  return Response.json({...current, annotations: JSON.parse(init.body).annotations});
};`);
	const call = ({ args = [], conv = root, fault = "", address = "127.0.0.1:23456" } = {}) =>
		invoke("antigravity-title.mjs", {
			before: ["--import", pathToFileURL(shim).href],
			after: ["--type", "修复", "--topic", "采购回写异常", ...args],
		}, "", { FIXTURE: JSON.stringify(conv), FAULT: fault, ANTIGRAVITY_LS_ADDRESS: address,
			ANTIGRAVITY_CSRF_TOKEN: "SENSITIVE_TOKEN", ANTIGRAVITY_CONVERSATION_ID: "current" });
	return { call, requests: () => existsSync(events) ? readFileSync(events, "utf8").trim().split("\n").map(line => JSON.parse(line)) : [] };
}

test("Antigravity previews without a write, verifies the update, and names once", t => {
	const { call, requests } = service(t);
	assert.deepEqual(call({ args: ["--dry-run"] }), { status: "dry-run", title });
	assert.deepEqual(requests().map(x => x.method), ["GetConversation"]);
	assert.deepEqual(call(), { status: "updated", title });
	assert.equal(call().status, "skipped");
	const writes = requests().filter(x => x.method === "UpdateConversation");
	assert.deepEqual(writes.map(x => x.body), [{ conversationId: "current", annotations: { title } }]);
	assert.ok(requests().every(x => x.redirect === "error"));
});

test("an unconfirmed update is not reported as a success or sent twice", t => {
	const { call, requests } = service(t);
	assert.equal(call({ fault: "empty" }).status, "unverified");
	assert.notEqual(call().status, "updated");
	assert.equal(requests().filter(x => x.method === "UpdateConversation").length, 1);
});

for (const [label, options] of [
	["wrong conversation", { args: ["--force"], conv: { id: "other", metadata: { rootConversationId: "other", createTime: created } } }],
	["custom title", { conv: { ...root, annotations: { title: "手写标题" } } }],
	["unconfirmed root", { conv: { id: "current", metadata: { createTime: created } } }],
	["misspelled dry-run", { args: ["--dryrun"] }],
	["remote endpoint", { address: "example.invalid:23456" }],
	["failed read", { fault: "http" }],
]) {
	test(`Antigravity skips ${label} without a write or sensitive output`, t => {
		const { call, requests } = service(t);
		assert.equal(call(options).status, "skipped");
		assert.ok(requests().every(x => x.method === "GetConversation"));
		if (options.address || label === "misspelled dry-run") assert.deepEqual(requests(), []);
	});
}
