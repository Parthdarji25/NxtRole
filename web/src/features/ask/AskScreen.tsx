"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { Screen } from "@/components/layout/screen";
import { Banner, ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { showToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { mediumDate } from "@/lib/dates";
import { ApiError } from "@/lib/http";
import { reasonFor, useAction } from "@/lib/useAction";

import { AnswerText, MessageView, Steps, type Decision } from "./MessageView";
import { askStream } from "./stream";
import type { ChatDetail, Chats, ChatSummary, Message, Step } from "./types";

export const SUGGESTIONS = [
  "What should I do today?",
  "Compare my offers",
  "Prep me for my next interview",
  "Which skills do I keep missing?",
];

const CHATS = ["chats"];
const chatKey = (id: string) => ["chat", id];

type Live = { chatId: string; question: string; steps: Step[]; text: string };

function ChatList({
  chats,
  chosen,
  pick,
}: {
  chats: ChatSummary[];
  chosen: string | null;
  pick: (id: string | null) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      <Button variant="ink" onClick={() => pick(null)}>
        + New chat
      </Button>
      <h2 className="kicker">Chats</h2>
      {chats.length === 0 && <p className="text-sm text-ink-3">None yet.</p>}
      <ul className="-mt-1 flex flex-col gap-0.5">
        {chats.map((chat) => (
          <li key={chat.id}>
            <button
              type="button"
              aria-current={chat.id === chosen ? "true" : undefined}
              onClick={() => pick(chat.id)}
              className={cn(
                "flex min-h-11 w-full flex-col rounded-lg px-3 py-2 text-left",
                chat.id === chosen && "bg-card shadow-[inset_3px_0_0_var(--color-blue)]",
              )}
            >
              <span className="text-sm leading-snug font-semibold break-words">{chat.title}</span>
              <span className="text-xs text-ink-3">{mediumDate(new Date(chat.last_used_at))}</span>
            </button>
          </li>
        ))}
      </ul>
      <p className="text-xs text-ink-3">Chats are kept for 30 days, then deleted.</p>
    </div>
  );
}

function About({ tools }: { tools: string[] }) {
  return (
    <aside
      aria-label="What Ask NxtRole can do"
      className="hidden min-w-0 flex-[1_1_230px] flex-col gap-5 xl:flex xl:max-w-[280px]"
    >
      <div className="flex flex-col">
        <h2 className="kicker pb-2">Tools it can use</h2>
        <ul>
          {tools.map((tool) => (
            <li key={tool} className="border-t border-rule py-1.5 text-[13px]">
              {tool}
            </li>
          ))}
        </ul>
        <p className="border-t border-rule pt-2 text-xs text-ink-3">
          Never: send messages, delete anything or change settings.
        </p>
      </div>
      <details className="rounded-xl border border-rule bg-card px-4 py-3">
        <summary className="min-h-8 cursor-pointer font-semibold">How it works</summary>
        <p className="pt-1 text-[13px] text-ink-2">
          An agent picks the tools, writes its answer as you read, and waits at every change until
          you approve it. Each chat is saved, so a waiting chat picks up where it stopped.
        </p>
      </details>
      <p className="text-xs text-ink-3">
        Your name, email and phone are removed before any AI call. Tools only read your own records.
      </p>
    </aside>
  );
}

function Rename({ chat, done }: { chat: ChatSummary; done: (deleted: boolean) => void }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(chat.title);
  const save = useAction(async () => {
    await api(`/api/chats/${chat.id}`, { method: "PATCH", body: { title } });
    setOpen(false);
    done(false);
  });
  const remove = useAction(async () => {
    await api(`/api/chats/${chat.id}`, { method: "DELETE" });
    setOpen(false);
    showToast("Chat deleted");
    done(true);
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <button
        type="button"
        className="hit-target text-[13px] text-ink-3 underline"
        onClick={() => {
          setTitle(chat.title);
          setOpen(true);
        }}
      >
        Rename or delete
      </button>
      {open && (
        <DialogContent title="This chat" description="Deleting a chat cannot be undone.">
          <form
            className="flex flex-col gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (title.trim()) void save.run();
            }}
          >
            <Field label="Name">
              {(control) => (
                <Input
                  {...control}
                  maxLength={80}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                />
              )}
            </Field>
            <FormProblem>{save.problem ?? remove.problem}</FormProblem>
            <div className="flex flex-wrap gap-3">
              <Button type="submit" variant="ink" loading={save.busy} disabled={!title.trim()}>
                Save
              </Button>
              <Button loading={remove.busy} onClick={() => void remove.run()}>
                Delete chat
              </Button>
              <DialogClose asChild>
                <Button>Cancel</Button>
              </DialogClose>
            </div>
          </form>
        </DialogContent>
      )}
    </Dialog>
  );
}

function Conversation({ data }: { data: Chats }) {
  const queries = useQueryClient();
  // undefined: not chosen yet, so the newest chat is shown. null: a new chat.
  const [picked, setPicked] = useState<string | null | undefined>(undefined);
  const chosen = picked === undefined ? (data.chats[0]?.id ?? null) : picked;
  const chat = useQuery({
    queryKey: chatKey(chosen ?? ""),
    queryFn: () => api<ChatDetail>(`/api/chats/${chosen}`),
    enabled: chosen !== null,
    retry: false,
  });
  const [input, setInput] = useState("");
  const [live, setLive] = useState<Live | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [listOpen, setListOpen] = useState(false);
  const stopper = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  // Leaving the screen stops the answer being written.
  useEffect(() => () => stopper.current?.abort(), []);

  const messages: Message[] = chosen ? (chat.data?.messages ?? []) : [];
  const waiting = messages.some((message) => message.card?.status === "pending");
  const here = live && live.chatId === chosen ? live : null;

  async function refresh(chatId: string) {
    await Promise.all([
      queries.invalidateQueries({ queryKey: chatKey(chatId) }),
      queries.invalidateQueries({ queryKey: CHATS }),
    ]);
  }

  async function ask(question: string) {
    const text = question.trim();
    if (!text || live) return;
    setProblem(null);
    let chatId = chosen;
    const controller = new AbortController();
    stopper.current = controller;
    try {
      if (!chatId) {
        chatId = (await api<{ chat_id: string }>("/api/chats", { method: "POST" })).chat_id;
        setPicked(chatId);
      }
      setPicked(chatId);
      setInput("");
      setLive({ chatId, question: text, steps: [], text: "" });
      await askStream(chatId, text, controller.signal, (event) => {
        end.current?.scrollIntoView?.({ block: "nearest" });
        setLive((now) => {
          if (!now) return now;
          if (event.type === "step") return { ...now, steps: [...now.steps, event] };
          if (event.type === "text") return { ...now, text: now.text + event.delta };
          return now;
        });
      });
    } catch (error) {
      setProblem(reasonFor(error));
      // Nothing was saved, so the words are given back.
      if (error instanceof ApiError && error.code !== "interrupted") setInput(text);
    } finally {
      stopper.current = null;
      if (chatId) {
        // A stopped answer is saved a moment after the connection closes.
        if (controller.signal.aborted) await new Promise((done) => setTimeout(done, 400));
        await refresh(chatId);
      }
      setLive(null);
    }
  }

  const decision = useAction(async (messageId: string, body: Decision) => {
    await api(`/api/chats/${chosen}/messages/${messageId}/decide`, { method: "POST", body });
    await Promise.all(
      [chatKey(chosen!), ["pipeline"], ["today"]].map((queryKey) =>
        queries.invalidateQueries({ queryKey }),
      ),
    );
  });
  const undo = useAction(async (eventId: string) => {
    await api(`/api/events/${eventId}/undo`, { method: "POST" });
    showToast("Change undone");
    await refresh(chosen!);
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(input);
  }
  function key(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void ask(input);
    }
  }
  const pick = (id: string | null) => {
    setPicked(id);
    setProblem(null);
    setListOpen(false);
  };
  // While an answer is written, the saved copy of the question would show twice.
  const shown = here
    ? messages.filter((m) => !(m.status === "writing" || m.text === here.question))
    : messages;
  const empty = shown.length === 0 && !here;
  const off = !data.can_answer;
  // The newest message, with any suggestion on it, stays above the message box.
  const count = messages.length;
  useEffect(() => {
    if (count) end.current?.scrollIntoView?.({ block: "nearest" });
  }, [count]);

  return (
    <div className="flex flex-wrap items-start gap-8">
      <aside aria-label="Chats" className="hidden w-[200px] shrink-0 lg:block">
        <ChatList chats={data.chats} chosen={chosen} pick={pick} />
      </aside>
      <section aria-label="Conversation" className="flex min-w-0 flex-[999_1_440px] flex-col gap-5">
        <div className="flex gap-2 lg:hidden">
          <Button size="sm" onClick={() => setListOpen(true)}>
            Chats
          </Button>
          <Button size="sm" onClick={() => pick(null)}>
            + New chat
          </Button>
        </div>
        {off && (
          <Banner tag="AI is off">
            Ask needs the Groq key and Zero Data Retention. See Settings, AI models.
          </Banner>
        )}
        <div role="log" aria-live="polite" aria-label="Messages" className="flex flex-col gap-5">
          {chosen && chat.isError && !here && (
            <ErrorState onRetry={() => void chat.refetch()}>{reasonFor(chat.error)}</ErrorState>
          )}
          {chosen && !chat.data && !chat.isError && !here && (
            <ListSkeleton rows={2} label="Loading the chat" />
          )}
          {empty && (!chosen || chat.data) && (
            <div className="flex flex-col gap-2 py-9">
              <h2 className="heading text-[34px] leading-tight">What do you want to know?</h2>
              <p className="text-ink-2">
                Ask about your jobs, pipeline, offers, notes or interviews. NxtRole looks things up
                with its tools and shows its sources.
              </p>
            </div>
          )}
          {shown.map((message) => (
            <MessageView
              key={message.id}
              message={message}
              decide={(id, body) => void decision.run(id, body)}
              busy={decision.busy || undo.busy}
              problem={decision.problem}
              undo={(eventId) => void undo.run(eventId)}
            />
          ))}
          {here && (
            <>
              <div className="max-w-[78%] self-end rounded-[14px] rounded-br-[4px] bg-ink px-3.5 py-2.5 break-words whitespace-pre-wrap text-paper">
                {here.question}
              </div>
              <div className="flex flex-col gap-2.5">
                <Steps steps={here.steps} running={!here.text} />
                {here.text && <AnswerText text={here.text} sources={[]} />}
              </div>
            </>
          )}
          <div ref={end} className="scroll-mb-56" />
        </div>
        {/* Above the phone tab bar, which is 84px tall. */}
        <div className="sticky bottom-[84px] flex flex-col gap-2.5 bg-paper pt-3 pb-1.5 md:bottom-0">
          {empty && !off && (
            <div role="group" aria-label="Suggestions" className="flex flex-wrap gap-2">
              {SUGGESTIONS.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  onClick={() => void ask(suggestion)}
                  className="hit-target min-h-9 rounded-full border border-rule-2 px-3 text-[13px] text-ink-2"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          )}
          <FormProblem>{problem ?? undo.problem}</FormProblem>
          <form
            onSubmit={submit}
            className="flex items-end gap-2 rounded-[14px] border border-rule-2 bg-card p-2"
          >
            <Textarea
              aria-label="Message"
              rows={2}
              maxLength={1_000}
              value={input}
              disabled={off || waiting}
              placeholder={waiting ? "Decide on the suggestion first" : "Ask about your job search"}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={key}
              className="min-h-10 flex-1 resize-none border-none bg-transparent"
            />
            {live ? (
              <Button variant="ink" onClick={() => stopper.current?.abort()}>
                Stop
              </Button>
            ) : (
              <Button type="submit" variant="primary" disabled={off || waiting || !input.trim()}>
                Send
              </Button>
            )}
          </form>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span role="status" className="text-xs text-ink-3">
              {live
                ? "Answering…"
                : waiting
                  ? "Waiting for your decision."
                  : "Answers come from your own records."}
            </span>
            {chat.data && chosen && !live && (
              <Rename
                key={chosen}
                chat={chat.data.chat}
                done={(deleted) => {
                  if (deleted) setPicked(undefined);
                  void refresh(chosen);
                }}
              />
            )}
          </div>
        </div>
      </section>
      <About tools={data.tools} />
      <Sheet open={listOpen} onOpenChange={setListOpen}>
        {listOpen && (
          <SheetContent title="Chats" kicker="Ask NxtRole">
            <ChatList chats={data.chats} chosen={chosen} pick={pick} />
          </SheetContent>
        )}
      </Sheet>
    </div>
  );
}

function Ask() {
  const chats = useQuery({ queryKey: CHATS, queryFn: () => api<Chats>("/api/chats") });
  if (!chats.data) {
    return chats.isError ? (
      <ErrorState onRetry={() => void chats.refetch()}>{reasonFor(chats.error)}</ErrorState>
    ) : (
      <ListSkeleton rows={3} label="Loading your chats" />
    );
  }
  return <Conversation data={chats.data} />;
}

/** Ask NxtRole (FR-159 to FR-166). Text only (D-008). */
export function AskScreen() {
  return (
    <Screen
      title="Ask NxtRole"
      lead="Answers come from your own jobs, pipeline, notes and interview log, with sources. Any change waits for your approval."
      back={{ label: "More", href: "/more" }}
    >
      <Ask />
    </Screen>
  );
}
