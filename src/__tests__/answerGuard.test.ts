import { describe, it, expect } from 'vitest';
import { MAX_ANSWER_WORDS, capAnswerWords, countWords, isNonsenseQuery, sanitizeModelAnswer, stripContextNotes } from '../ai/answerGuard';

describe('answerGuard', () => {
  it('caps at 75 words on a sentence boundary', () => {
    const text = `${'word '.repeat(70).trim()}. ${'extra '.repeat(20).trim()}.`;
    const capped = capAnswerWords(text);
    expect(MAX_ANSWER_WORDS).toBe(75);
    expect(countWords(capped)).toBeLessThanOrEqual(75);
    expect(capped.endsWith('.')).toBe(true);
  });

  it('rejects repeated garbage', () => {
    expect(sanitizeModelAnswer('you are '.repeat(30)).ok).toBe(false);
    expect(sanitizeModelAnswer('same same same same same same answer here').ok).toBe(false);
  });

  it('rejects invented follow-up question lists', () => {
    const text = 'I work at 4T. What next? Why that? How so? When then?';
    expect(sanitizeModelAnswer(text).ok).toBe(false);
  });

  it('strips context-note leakage', () => {
    const leaked =
      'I build dashboards at 4T Manufacturing. (Note: The provided context does not support the last phrase "jhjbknbkjkkjnkjnnk," so it is disregarded.)';
    const result = sanitizeModelAnswer(leaked);
    expect(result.ok).toBe(true);
    expect(result.answer).toBe('I build dashboards at 4T Manufacturing.');
    expect(stripContextNotes('Based on the context, I work at 4T.')).not.toMatch(/context/i);
  });

  it('flags keyboard-mash nonsense, not real questions', () => {
    expect(isNonsenseQuery('jhjbknbkjkkjnkjnnk')).toBe(true);
    expect(isNonsenseQuery('asdfghjkl qwertyuiop')).toBe(true);
    expect(isNonsenseQuery('What are you doing at 4T Manufacturing?')).toBe(false);
    expect(isNonsenseQuery('Tell me about Playwright and ShopKeeper')).toBe(false);
  });

  it('strips role markers and keeps a normal answer', () => {
    const result = sanitizeModelAnswer(
      'assistant> Right now I am a Technical Product Manager at 4T Manufacturing.',
    );
    expect(result.ok).toBe(true);
    expect(result.answer.startsWith('Right now')).toBe(true);
  });
});
