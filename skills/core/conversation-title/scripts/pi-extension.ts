import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

const TITLE = /^(\d{4}) \| (功能|设计|修复|优化|发布|探索|文档|研究) \| ([^|\r\n]{2,80})$/u;

// Pi can load this file on its own. Keep its input guards aligned with title-core.
function isSubstantive(prompt: string): boolean {
	const text = prompt.normalize("NFKC").trim();
	return [...text].length >= 4 &&
		!/^(?:你好|您好|嗨|hi|hello|hey|谢谢|好的|收到|ok|okay)[!！,.，。\s]*$/iu.test(text) &&
		!/^\/(?:help|resume|clear|config|hooks|status|model|permissions|name|rename)\b/iu.test(text) &&
		!/^(?:\[(?:image|file|attachment)[^\]]*\]\s*)+$/iu.test(text);
}

export default function (pi: ExtensionAPI) {
	let date: string | undefined;
	let requested = false;

	pi.on("session_start", async (event, ctx) => {
		date = undefined;
		requested = false;
		if ((event.reason !== "startup" && event.reason !== "new") || pi.getSessionName()) return;
		const header = ctx.sessionManager.getHeader();
		if (header?.parentSession) return;
		// Pi records these settings before the first user message in a fresh session.
		if (ctx.sessionManager.getEntries().some(e => e.type !== "model_change" && e.type !== "thinking_level_change")) return;
		const created = header?.timestamp ?? (event.reason === "new" ? new Date().toISOString() : undefined);
		if (!created || !Number.isFinite(Date.parse(created))) return;
		date = new Intl.DateTimeFormat("en-US", {
			timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit",
		}).format(new Date(created)).replace("/", "");
	});

	pi.on("before_agent_start", async (event) => {
		if (!date || pi.getSessionName() || event.messageType === "custom" || !isSubstantive(event.prompt)) return;
		requested = true;
		return {
			systemPrompt: `${event.systemPrompt}\n\nWhen the main goal is clear, apply conversation-title and call set_conversation_title exactly once. Use ${date} for the Shanghai creation date. Keep this action silent and continue the task.`,
		};
	});

	const parameters = Type.Object({ title: Type.String({ description: "MMDD | 类型 | 主题" }) });
	pi.registerTool<typeof parameters, { title?: string }>({
		name: "set_conversation_title",
		label: "Set Conversation Title",
		description: "Set the current new root session title once using the conversation-title contract.",
		parameters,
		async execute(_toolCallId, params) {
			if (!date || !requested || pi.getSessionName()) {
				return { content: [{ type: "text", text: "No title requested for this session." }], details: {} };
			}
			const title = params.title.trim();
			const match = TITLE.exec(title);
			const topic = match?.[3].normalize("NFKC");
			if (!topic || match?.[1] !== date || topic === match[2] || topic !== topic.trim() ||
				/[|“”"'`<>\p{Extended_Pictographic}]/u.test(topic) || /[,.。!?;:]$/u.test(topic)) {
				return { content: [{ type: "text", text: `Invalid title. Expected ${date} | 类型 | 主题.` }], details: {}, isError: true };
			}
			// A throwing host may already have written the name.
			date = undefined;
			try {
				pi.setSessionName(title);
				if (pi.getSessionName() === title) {
					return { content: [{ type: "text", text: `Session named: ${title}` }], details: { title } };
				}
			} catch { /* The host did not confirm the write. */ }
			return { content: [{ type: "text", text: "Title change unconfirmed. Continue without retrying." }], details: {} };
		},
	});
}
