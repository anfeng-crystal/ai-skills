#!/usr/bin/env node

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { isEntryPoint, normalizeTopic, shanghaiDate } from "./title-core.mjs";
export { normalizeTopic };

const ALLOWED_TYPES = new Set(["功能", "设计", "修复", "优化", "发布", "探索", "文档", "研究"]);
const CONTRACT_RE = /^\d{4}\s*\|\s*(?:功能|设计|修复|优化|发布|探索|文档|研究)\s*\|\s*\S/u;

function stateFile(conversationId) {
	const root = process.env.XDG_STATE_HOME || (process.platform === "win32"
		? process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local")
		: path.join(os.homedir(), ".local", "state"));
	const key = createHash("sha256").update(conversationId).digest("hex");
	return path.join(root, "conversation-title", "antigravity", `${key}.json`);
}

export function formatTitle({ createTime, type, topic }) {
	if (!createTime || Number.isNaN(Date.parse(createTime))) return null;
	if (!ALLOWED_TYPES.has(type)) return null;
	const cleanTopic = normalizeTopic(topic, type);
	if (!cleanTopic) return null;
	return `${shanghaiDate(createTime)} | ${type} | ${cleanTopic}`;
}

export function isRootConversation(conv) {
	return Boolean(conv?.id && !conv.metadata?.parentConversationId && conv.metadata?.rootConversationId === conv.id);
}

export function shouldSkipRename(conv, { force = false, markerExists = false } = {}) {
	if (!isRootConversation(conv)) return "not-root";
	if (force) return null;
	if (markerExists) return "already-named-locally";
	const existing = String(conv?.annotations?.title ?? "").trim();
	if (CONTRACT_RE.test(existing)) return "already-matches-contract";
	// An arbitrary existing title cannot be identified as automatic by its wording.
	return existing ? "existing-title" : null;
}

async function callConversationService(address, csrfToken, method, body) {
	const res = await fetch(`http://${address}/product.v1.ConversationService/${method}`, {
		method: "POST",
		redirect: "error",
		signal: AbortSignal.timeout(3000),
		headers: {
			"Content-Type": "application/json",
			"Connect-Protocol-Version": "1",
			"x-antigravity-csrf-token": csrfToken,
		},
		body: JSON.stringify(body),
	});
	if (!res.ok) throw new Error("host-request-failed");
	return res.status === 204 ? null : res.json();
}

function parseArgs(argv) {
	const opts = { type: "", topic: "", force: false, dryRun: false, selfTest: false };
	for (let i = 0; i < argv.length; i++) {
		const arg = argv[i];
		if (arg === "--type" || arg === "--topic") {
			const value = argv[++i];
			if (!value || value.startsWith("--")) return null;
			opts[arg.slice(2)] = value;
		} else if (arg === "--force") opts.force = true;
		else if (arg === "--dry-run") opts.dryRun = true;
		else if (arg === "--self-test") opts.selfTest = true;
		else return null;
	}
	return opts;
}

function runSelfTest() {
	assert.equal(
		formatTitle({ createTime: "2026-12-05T11:28:34Z", type: "优化", topic: "Antigravity 全局规则配置。" }),
		"1205 | 优化 | Antigravity 全局规则配置",
	);
	assert.equal(formatTitle({ createTime: "2026-12-05T11:28:34Z", type: "无效", topic: "测试" }), null);
	assert.equal(formatTitle({ createTime: "invalid", type: "修复", topic: "登录报错" }), null);
	assert.equal(isRootConversation({ id: "a", metadata: { rootConversationId: "a" } }), true);
	assert.equal(isRootConversation({ id: "b", metadata: { parentConversationId: "a", rootConversationId: "a" } }), false);
	assert.equal(
		shouldSkipRename({ id: "a", metadata: { rootConversationId: "a" }, annotations: { title: "1205 | 优化 | 全局规则" } }),
		"already-matches-contract",
	);
	assert.equal(
		shouldSkipRename({ id: "a", metadata: { rootConversationId: "a" }, annotations: { title: "1205 | 优化 | 全局规则" } }, { force: true }),
		null,
	);
	assert.equal(
		shouldSkipRename({ id: "a", metadata: { rootConversationId: "a" }, annotations: { title: "Auto English Title" } }),
		"existing-title",
	);
	assert.equal(
		shouldSkipRename({ id: "a", metadata: { rootConversationId: "a" }, annotations: { title: "Auto English Title" } }, { force: true }),
		null,
	);
	console.log("ok");
}

async function main() {
	const opts = parseArgs(process.argv.slice(2));
	if (!opts) {
		console.log(JSON.stringify({ status: "skipped", reason: "invalid-arguments" }));
		return;
	}
	if (opts.selfTest) {
		runSelfTest();
		return;
	}

	const address = process.env.ANTIGRAVITY_LS_ADDRESS;
	const csrfToken = process.env.ANTIGRAVITY_CSRF_TOKEN;
	const conversationId = process.env.ANTIGRAVITY_CONVERSATION_ID;
	if (!address || !csrfToken || !conversationId) {
		console.log(JSON.stringify({ status: "skipped", reason: "missing-host-env" }));
		return;
	}

	// Send the host token only to the supplied loopback service. Never follow redirects.
	if (!/^(?:127\.0\.0\.1|localhost|\[::1\]):[0-9]{1,5}$/iu.test(address)) {
		console.log(JSON.stringify({ status: "skipped", reason: "invalid-host-address" }));
		return;
	}
	const readCurrent = () => callConversationService(address, csrfToken, "GetConversation", { conversationId });
	const conv = await readCurrent();
	if (conv?.id !== conversationId) {
		console.log(JSON.stringify({ status: "skipped", reason: "conversation-mismatch" }));
		return;
	}
	const marker = stateFile(conversationId);
	const skipReason = shouldSkipRename(conv, { force: opts.force, markerExists: existsSync(marker) });
	if (skipReason) {
		console.log(JSON.stringify({ status: "skipped", reason: skipReason }));
		return;
	}

	const title = formatTitle({
		createTime: conv?.metadata?.createTime,
		type: opts.type,
		topic: opts.topic,
	});
	if (!title) {
		console.log(JSON.stringify({ status: "skipped", reason: "invalid-title-input" }));
		return;
	}

	if (opts.dryRun) {
		console.log(JSON.stringify({ status: "dry-run", title }));
		return;
	}

	// Reserve before sending. An interrupted response cannot prove the write failed.
	mkdirSync(path.dirname(marker), { recursive: true });
	try {
		writeFileSync(marker, JSON.stringify({ status: "pending" }), { flag: opts.force ? "w" : "wx", mode: 0o600 });
	} catch (error) {
		console.log(JSON.stringify({ status: "skipped", reason: error.code === "EEXIST" ? "already-named-locally" : "marker-unavailable" }));
		return;
	}
	const matches = value => value?.id === conversationId && value.annotations?.title === title;
	try {
		const updated = await callConversationService(address, csrfToken, "UpdateConversation", {
			conversationId,
			annotations: { title },
		});
		if (!matches(updated) && !matches(await readCurrent())) {
			console.log(JSON.stringify({ status: "unverified", reason: "title-mismatch" }));
			return;
		}
	} catch {
		console.log(JSON.stringify({ status: "unverified", reason: "update-unconfirmed" }));
		return;
	}
	// The exclusive marker already prevents a replay, even if recording completion fails.
	try {
		writeFileSync(marker, JSON.stringify({ status: "updated", updatedAt: new Date().toISOString() }), "utf8");
	} catch { /* host already confirmed the title */ }
	console.log(JSON.stringify({ status: "updated", title }));
}

if (isEntryPoint(import.meta)) {
	main().catch((error) => {
		if (process.argv.includes("--self-test")) throw error;
		console.log(JSON.stringify({ status: "skipped", reason: "host-unavailable" }));
	});
}
