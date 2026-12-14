import { describe, expect, it, vi } from 'vitest';
import { avatarEventMessage, isAvatarEventMessage, postAvatarEvent } from '../chat/avatarEvents';

describe('avatarEvents', () => {
  it('builds a tagged state message with no user content', () => {
    expect(avatarEventMessage('thinking')).toEqual({
      source: 'kishan-assistant',
      type: 'avatar-state',
      event: 'thinking',
    });
  });

  it('recognises its own messages and rejects others', () => {
    expect(isAvatarEventMessage(avatarEventMessage('user-typing'))).toBe(true);
    expect(isAvatarEventMessage({ source: 'other', type: 'avatar-state', event: 'thinking' })).toBe(false);
    expect(isAvatarEventMessage({ source: 'kishan-assistant', type: 'avatar-state', event: 'bogus' })).toBe(false);
    expect(isAvatarEventMessage(null)).toBe(false);
  });

  it('posts to the referrer origin when embedded', () => {
    const target = { postMessage: vi.fn() };
    expect(postAvatarEvent('answering', target, 'https://www.kishanborad.com/work')).toBe(true);
    expect(target.postMessage).toHaveBeenCalledWith(
      avatarEventMessage('answering'),
      'https://www.kishanborad.com',
    );
  });

  it('does nothing when not embedded', () => {
    expect(postAvatarEvent('ready', null)).toBe(false);
  });
});
