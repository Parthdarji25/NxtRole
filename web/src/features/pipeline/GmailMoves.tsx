import { Button } from "@/components/ui/button";

import { stageLabel, type GmailMove } from "./types";

const NAMED = 3;

/** "Moved X to Interview and Y to Closed." */
export function movedWords(moves: GmailMove[]): string {
  const named = moves.slice(0, NAMED).map((move) => `${move.company} to ${stageLabel(move.stage)}`);
  const more = moves.length - named.length;
  const parts = more > 0 ? [...named, `${more} more`] : named;
  const last = parts.pop();
  return `Moved ${parts.length ? `${parts.join(", ")} and ${last}` : last}.`;
}

/** What Gmail moved since the owner last looked (FR-103). */
export function GmailMoves({
  moves,
  busy,
  onSeen,
}: {
  moves: GmailMove[];
  busy: boolean;
  onSeen: () => void;
}) {
  if (moves.length === 0) return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-[10px] bg-blue-soft px-4 py-2.5 text-sm"
    >
      <span className="min-w-0 flex-[1_1_260px]">
        {movedWords(moves)} Open a card to see why, or undo the move.
      </span>
      <Button variant="text" size="sm" loading={busy} onClick={onSeen}>
        Got it
      </Button>
    </div>
  );
}
