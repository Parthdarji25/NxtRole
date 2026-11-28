/** "Saved. Undo": takes a change back through its history event (golden rule 2). */
import { showToast, showUndoToast } from "@/components/ui/toast";

import { api } from "./api";
import { reasonFor } from "./useAction";

export function offerUndo({
  eventId,
  saved,
  undone,
  refresh,
}: {
  /** One history event, or several made together. null or none: nothing changed. */
  eventId: string | string[] | null;
  saved: string;
  undone: string;
  /** Reads what is stored now, so the screen shows it. */
  refresh: () => Promise<unknown>;
}): void {
  const events = eventId === null ? [] : [eventId].flat();
  if (events.length === 0) return;
  async function undo() {
    try {
      for (const id of events) await api(`/api/events/${id}/undo`, { method: "POST" });
      await refresh();
      showToast(undone);
    } catch (error) {
      showToast(reasonFor(error));
      // Some of several changes may have been taken back.
      if (events.length > 1) await refresh();
    }
  }
  showUndoToast(saved, () => void undo());
}
