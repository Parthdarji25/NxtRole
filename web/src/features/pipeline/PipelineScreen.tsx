"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { showToast } from "@/components/ui/toast";
import { EMPTY_STATES } from "@/content/emptyStates";
import { ApiError } from "@/lib/http";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

import * as calls from "./api";
import { CardPanel, type CardActions, type Panel } from "./CardPanel";
import { CompareDialog } from "./CompareDialog";
import { GmailMoves } from "./GmailMoves";
import { CompareButton, PipelineView } from "./PipelineView";
import { clockTime } from "./time";
import { REASONS, stageLabel, type Board, type Card, type Changed, type Stage } from "./types";

const isConflict = (error: unknown) => error instanceof ApiError && error.code === "conflict";

/** What a drop onto a stage means, or why it cannot happen. */
export function dropMeaning(
  card: Card,
  to: Stage,
): "apply" | "round" | "offer" | "close" | { refused: string } {
  if (card.stage === "saved" && to === "applied") return "apply";
  if (card.stage === "applied" && to === "interview") return "round";
  if (card.stage === "interview" && to === "offer") return "offer";
  if (to === "closed" && card.closings.length > 0) return "close";
  return {
    refused: `${card.company} can only move forward one stage at a time, from ${stageLabel(card.stage)}.`,
  };
}

/** The pipeline (FR-097 to FR-107): the board, one card's panel and the comparison. */
export function PipelineScreen({ initialCard = null }: { initialCard?: string | null }) {
  const queries = useQueryClient();
  const [openId, setOpenId] = useState<string | null>(initialCard);
  const [panel, setPanel] = useState<Panel>(null);
  const [comparing, setComparing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const board = useQuery({ queryKey: calls.PIPELINE, queryFn: calls.getBoard });
  const detail = useQuery({
    queryKey: calls.cardKey(openId ?? ""),
    queryFn: () => calls.getCard(openId!),
    enabled: openId !== null,
  });
  const refresh = () => calls.refreshPipeline(queries);

  function show(card: Card | null, next: Panel = null) {
    setOpenId(card?.id ?? null);
    setPanel(next);
    setProblem(null);
    setConflict(false);
  }

  /** One change at a time, with Undo; a failure is said where the change was made. */
  async function change(
    task: () => Promise<Changed>,
    saved: string,
    { optimistic }: { optimistic?: (board: Board) => Board } = {},
  ): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setProblem(null);
    const before = queries.getQueryData<Board>(calls.PIPELINE);
    if (optimistic && before) {
      await queries.cancelQueries({ queryKey: calls.PIPELINE, exact: true });
      queries.setQueryData<Board>(calls.PIPELINE, optimistic(before));
    }
    try {
      const done = await task();
      await refresh();
      offerUndo({ eventId: done.event_id, saved, undone: "Change undone", refresh });
      return true;
    } catch (error) {
      // Put back what the screen showed before.
      if (optimistic && before) queries.setQueryData(calls.PIPELINE, before);
      if (isConflict(error)) setConflict(true);
      setProblem(reasonFor(error));
      if (openId === null) showToast(reasonFor(error));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const moved = (card: Card, to: Stage) => (shown: Board) => ({
    ...shown,
    cards: shown.cards.map((each) => (each.id === card.id ? { ...each, stage: to } : each)),
  });

  const actions: CardActions = {
    markApplied: (card) =>
      void change(
        () =>
          calls.moveCard(
            card.id,
            { to_stage: "applied", version: card.version },
            crypto.randomUUID(),
          ),
        `${card.company} moved to Applied`,
        { optimistic: moved(card, "applied") },
      ),
    close: (card, reason) =>
      void change(
        () =>
          calls.moveCard(
            card.id,
            { to_stage: "closed", close_reason: reason, version: card.version },
            crypto.randomUUID(),
          ),
        `${card.company} moved to ${REASONS[reason]}`,
        { optimistic: moved(card, "closed") },
      ),
    reapply: (card) =>
      void (async () => {
        let made: string | null = null;
        const done = await change(async () => {
          const answer = await calls.reapply(card.id, crypto.randomUUID());
          made = answer.application_id;
          return answer;
        }, "");
        if (done && made) {
          showToast(`New application for ${card.company} created and linked`);
          setOpenId(made);
        }
      })(),
    addRound: (card, values) =>
      change(
        () =>
          calls.addRound(
            card.id,
            { ...values, time: clockTime(values.time)!, version: card.version },
            crypto.randomUUID(),
          ),
        card.stage === "applied" ? `${card.company} moved to Interview` : "Round added",
      ),
    moveRound: (card, round, values) =>
      change(
        () =>
          calls.changeRound(card.id, round.id, {
            date: values.date,
            time: clockTime(values.time)!,
            tz: values.tz,
            version: card.version,
          }),
        "Round rescheduled; the old time stays in history",
      ),
    roundStatus: (card, round, status) =>
      void change(
        () => calls.changeRound(card.id, round.id, { status, version: card.version }),
        status === "done"
          ? `${round.name} marked done. Log the questions in Progress while they’re fresh.`
          : `${round.name} cancelled`,
      ),
    roundOutcome: (card, round, outcome) =>
      void change(
        () => calls.changeRound(card.id, round.id, { outcome, version: card.version }),
        "Outcome saved",
      ),
    saveOffer: (card, offer) =>
      change(
        () => calls.saveOffer(card.id, offer, card.version, crypto.randomUUID()),
        card.stage === "interview" ? "Offer recorded" : "Offer saved",
      ),
    saveNotes: (card, notes) =>
      change(() => calls.saveNotes(card.id, notes, card.version), "Notes saved"),
    remove: (card) =>
      void change(() => calls.deleteCard(card.id, card.version), `${card.company} deleted`).then(
        (done) => done && show(null),
      ),
    undo: (eventId) =>
      void change(async () => {
        await calls.undoEvent(eventId);
        return { event_id: null, application_id: openId ?? "" };
      }, "").then((done) => done && showToast("Change undone")),
  };

  function drop(card: Card, to: Stage) {
    const meaning = dropMeaning(card, to);
    if (meaning === "apply") actions.markApplied(card);
    else if (meaning === "round") show(card, { name: "round", editing: null });
    else if (meaning === "offer") show(card, { name: "offer" });
    else if (meaning === "close") {
      show(card);
      showToast("Choose why it is being closed.");
    } else showToast(meaning.refused);
  }

  const opened = board.data?.cards.find((card) => card.id === openId);
  const seen = useAction(async () => {
    const moves = board.data?.gmail_moves ?? [];
    await Promise.all(moves.map((move) => calls.seenEmail(move.email_id)));
    await refresh();
  });

  return (
    <Screen
      title="Pipeline"
      lead={board.data?.summary || undefined}
      actions={
        <CompareButton offers={board.data?.offers ?? 0} onClick={() => setComparing(true)} />
      }
    >
      <GmailMoves
        moves={board.data?.gmail_moves ?? []}
        busy={seen.busy}
        onSeen={() => void seen.run()}
      />
      {board.data ? (
        board.data.cards.length === 0 ? (
          <EmptyScreenState content={EMPTY_STATES.pipeline} />
        ) : (
          <PipelineView board={board.data} open={(card) => show(card)} drop={drop} />
        )
      ) : board.isError ? (
        <ErrorState onRetry={() => void board.refetch()} />
      ) : (
        <ListSkeleton rows={4} label="Loading your pipeline" />
      )}

      <Sheet open={openId !== null} onOpenChange={(open) => !open && show(null)}>
        {openId !== null && (
          <SheetContent
            title={detail.data?.card.company ?? opened?.company ?? "Application"}
            kicker={stageWords(detail.data?.card ?? opened)}
            className="w-[min(480px,100vw)] max-md:inset-x-0 max-md:top-auto max-md:max-h-[92%] max-md:w-full max-md:rounded-t-[18px] max-md:border-t max-md:border-l-0 max-md:p-5"
          >
            {detail.data ? (
              <CardPanel
                detail={detail.data}
                panel={panel}
                open={(next) => {
                  setPanel(next);
                  setProblem(null);
                }}
                actions={actions}
                busy={busy}
                problem={problem}
                conflict={conflict}
                reload={() => {
                  setConflict(false);
                  setProblem(null);
                  void refresh();
                }}
                compare={(board.data?.offers ?? 0) > 1 ? () => setComparing(true) : null}
              />
            ) : detail.isError ? (
              <ErrorState onRetry={() => void detail.refetch()} />
            ) : (
              <ListSkeleton rows={3} label="Loading the card" />
            )}
          </SheetContent>
        )}
      </Sheet>
      <CompareDialog open={comparing} close={() => setComparing(false)} />
    </Screen>
  );
}

function stageWords(card: Card | undefined): string | undefined {
  if (!card) return undefined;
  if (card.stage === "closed" && card.closed_reason) return REASONS[card.closed_reason];
  return stageLabel(card.stage);
}
