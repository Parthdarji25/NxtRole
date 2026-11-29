/** The shapes the API sends about Ask NxtRole. */

export type ChatSummary = { id: string; title: string; last_used_at: string };

export type Chats = { chats: ChatSummary[]; can_answer: boolean; tools: string[] };

export type Step = { tool: string; label: string; ok: boolean };

export type Source = { ref: string; title: string; href: string; quote: string };

export type Card = {
  status: "pending" | "approved" | "rejected" | "stale";
  change: "mark_applied" | "close" | "add_round" | "add_note" | "add_task";
  title: string;
  lines: string[];
  value: string;
  date: string;
  time: string;
  event_id: string | null;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: "writing" | "done" | "stopped" | "failed";
  steps: Step[];
  sources: Source[];
  card: Card | null;
  problem: string;
  created_at: string;
};

export type ChatDetail = { chat: ChatSummary; messages: Message[] };

/** What arrives while an answer is written. */
export type Event =
  | { type: "start"; id: string }
  | ({ type: "step" } & Step)
  | { type: "text"; delta: string }
  | { type: "done" | "error"; message: Message };
