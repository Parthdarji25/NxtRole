/** Copying what the owner will paste and send themselves. */
import type { Message, Pack } from "./types";

export const messageText = (message: Message) => `Subject: ${message.subject}\n\n${message.body}`;

export function packText(pack: Pack): string {
  const bullets = pack.bullets.map((bullet) => `• ${bullet.text}`).join("\n");
  const answers = pack.answers.map((each) => `${each.question}\n${each.answer}`).join("\n\n");
  return [bullets, pack.note, answers].filter(Boolean).join("\n\n");
}

/** True when the text reached the clipboard. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

const BLANK = /\[(?:\d{1,2}|[A-Za-z][A-Za-z ’']{0,40})\]/g;

/** The blanks still in some words, once each. */
export const blanksIn = (...texts: string[]) => [
  ...new Set(texts.flatMap((text) => text.match(BLANK) ?? [])),
];
