"use client";

import { useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { QUIET_EMPTY } from "@/content/emptyStates";
import { cn } from "@/lib/cn";

import { STAGES, type Board, type Card, type Stage } from "./types";

const DRAGGED = "application/x-nxtrole-card";

function CardButton({
  card,
  open,
  draggable = false,
}: {
  card: Card;
  open: (card: Card) => void;
  draggable?: boolean;
}) {
  return (
    <button
      type="button"
      draggable={draggable}
      onDragStart={(event: DragEvent) => {
        event.dataTransfer.setData(DRAGGED, card.id);
        event.dataTransfer.effectAllowed = "move";
      }}
      onClick={() => open(card)}
      className={cn(
        "flex w-full flex-col gap-1 rounded-[10px] border border-rule bg-card px-3.5 py-3 text-left text-ink",
        "transition-[transform,box-shadow] duration-200 hover:-translate-y-0.5 hover:border-rule-2 hover:shadow-overlay",
        card.due && "shadow-[inset_3px_0_0_var(--color-red)]",
      )}
    >
      <span className="heading text-[19px] leading-tight">{card.company}</span>
      <span className="text-[13px] text-ink-2">{card.role}</span>
      <span
        className={cn(
          "border-t border-dotted border-rule-2 pt-1.5 text-[13px]",
          card.due ? "font-semibold text-red-ink" : "text-ink-2",
        )}
      >
        {card.next}
      </span>
      {card.reapplied && <span className="kicker text-[11px] text-blue">Reapplied · linked</span>}
      {card.moved_by_gmail && (
        <span className="kicker text-[11px] text-blue">Moved by Gmail · undo inside</span>
      )}
      {Boolean(card.gmail_waiting) && (
        <span className="kicker text-[11px] text-amber">From Gmail · needs you</span>
      )}
    </button>
  );
}

/** The five stages side by side on a wide screen, and one at a time on a phone. */
export function PipelineView({
  board,
  open,
  drop,
}: {
  board: Board;
  open: (card: Card) => void;
  /** A card dragged onto a stage. Buttons in the card do the same. */
  drop: (card: Card, stage: Stage) => void;
}) {
  const [shown, setShown] = useState<Stage>("applied");
  const [over, setOver] = useState<Stage | null>(null);
  const inStage = (stage: Stage) => board.cards.filter((card) => card.stage === stage);

  function dropped(event: DragEvent, stage: Stage) {
    event.preventDefault();
    setOver(null);
    const card = board.cards.find((each) => each.id === event.dataTransfer.getData(DRAGGED));
    if (card && card.stage !== stage) drop(card, stage);
  }

  return (
    <>
      <div className="overflow-x-auto pb-1.5 max-md:hidden">
        <div className="grid min-w-[940px] grid-cols-5 gap-3">
          {STAGES.map((stage) => (
            <section
              key={stage.value}
              aria-label={`${stage.label} column`}
              onDragOver={(event) => {
                if (!event.dataTransfer.types.includes(DRAGGED)) return;
                event.preventDefault();
                setOver(stage.value);
              }}
              onDragLeave={() => setOver(null)}
              onDrop={(event) => dropped(event, stage.value)}
              className={cn(
                "flex min-h-[480px] flex-col gap-2.5 rounded-lg",
                over === stage.value && "bg-blue-soft",
              )}
            >
              <div className="flex items-baseline justify-between border-b border-rule pb-2">
                <h2 className="heading text-2xl">{stage.label}</h2>
                <span className="font-mono text-xs text-ink-3">{inStage(stage.value).length}</span>
              </div>
              {inStage(stage.value).map((card) => (
                <CardButton key={card.id} card={card} open={open} draggable />
              ))}
              {inStage(stage.value).length === 0 && (
                <p className="px-1 text-sm text-ink-3">{QUIET_EMPTY.pipelineStage}</p>
              )}
            </section>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-3 md:hidden">
        <div
          role="group"
          aria-label="Stages"
          className="-mx-4 flex gap-[18px] overflow-x-auto border-b border-rule px-4"
        >
          {STAGES.map((stage) => (
            <button
              key={stage.value}
              type="button"
              aria-pressed={shown === stage.value}
              onClick={() => setShown(stage.value)}
              className={cn(
                "min-h-11 shrink-0 border-b-2 text-[15px] font-semibold",
                shown === stage.value ? "border-blue text-ink" : "border-transparent text-ink-3",
              )}
            >
              {stage.label}{" "}
              <span className="font-mono text-xs text-ink-3">{inStage(stage.value).length}</span>
            </button>
          ))}
        </div>
        {inStage(shown).map((card) => (
          <CardButton key={card.id} card={card} open={open} />
        ))}
        {inStage(shown).length === 0 && (
          <p className="px-1 py-6 text-ink-3">{QUIET_EMPTY.pipelineStage}</p>
        )}
      </div>
    </>
  );
}

export function CompareButton({ offers, onClick }: { offers: number; onClick: () => void }) {
  if (offers < 2) return null;
  return (
    <Button variant="ink" onClick={onClick}>
      Compare offers ({offers})
    </Button>
  );
}
