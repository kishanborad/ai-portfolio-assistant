// State events for the embedding portfolio shell, so its avatar can react
// to what happens inside this iframe: user typing, question sent,
// answer being written. No question or answer text ever leaves the frame.
export type AvatarEvent =
  | 'ready'
  | 'activity'
  | 'user-typing'
  | 'thinking'
  | 'answering'
  | 'answered';

export interface AvatarEventMessage {
  source: 'kishan-assistant';
  type: 'avatar-state';
  event: AvatarEvent;
}

export function avatarEventMessage(event: AvatarEvent): AvatarEventMessage {
  return { source: 'kishan-assistant', type: 'avatar-state', event };
}

export function isAvatarEventMessage(data: unknown): data is AvatarEventMessage {
  if (typeof data !== 'object' || data === null) return false;
  const msg = data as Record<string, unknown>;
  return (
    msg.source === 'kishan-assistant' &&
    msg.type === 'avatar-state' &&
    ['ready', 'activity', 'user-typing', 'thinking', 'answering', 'answered'].includes(
      String(msg.event),
    )
  );
}

interface MessageTarget {
  postMessage: (message: AvatarEventMessage, targetOrigin: string) => void;
}

// Post to the parent window only when embedded. The referrer origin is
// used when available so the event is not broadcast to arbitrary frames.
export function postAvatarEvent(
  event: AvatarEvent,
  target: MessageTarget | null =
    typeof window !== 'undefined' && window.parent !== window ? window.parent : null,
  referrer: string = typeof document !== 'undefined' ? document.referrer : '',
): boolean {
  if (!target) return false;
  let origin = '*';
  try {
    if (referrer) origin = new URL(referrer).origin;
  } catch {
    origin = '*';
  }
  target.postMessage(avatarEventMessage(event), origin);
  return true;
}
