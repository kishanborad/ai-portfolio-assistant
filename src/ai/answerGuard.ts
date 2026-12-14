export const MAX_ANSWER_WORDS = 75;

export function countWords(text: string): number {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
}

export function capAnswerWords(text: string): string {
  const clean = text.trim().replace(/\s+/g, ' ');
  if (countWords(clean) <= MAX_ANSWER_WORDS) return clean;
  const sentences = clean.match(/[^.!?]+[.!?]+/g) ?? [];
  let kept = '';
  for (const sentence of sentences) {
    const next = kept ? `${kept} ${sentence.trim()}` : sentence.trim();
    if (countWords(next) > MAX_ANSWER_WORDS) break;
    kept = next;
  }
  if (kept) return kept;
  return `${clean.split(/\s+/).slice(0, MAX_ANSWER_WORDS).join(' ')}.`;
}

function isGarbage(words: string[], text: string): boolean {
  if (words.length < 1) return true;
  if ((text.match(/\?/g) ?? []).length > 2) return true;
  if (/\d{12,}|[^\w\s]{12,}/.test(text)) return true;
  const noLetters = words.filter((w) => !/[a-z]/i.test(w)).length;
  if (noLetters / words.length > 0.2) return true;
  let run = 1;
  for (let i = 1; i < words.length; i++) {
    run = words[i].toLowerCase() === words[i - 1].toLowerCase() ? run + 1 : 1;
    if (run >= 6) return true;
  }
  const seen = new Map<string, number>();
  for (let i = 0; i + 4 <= words.length; i++) {
    const gram = words.slice(i, i + 4).join(' ').toLowerCase();
    const count = (seen.get(gram) ?? 0) + 1;
    if (count >= 3) return true;
    seen.set(gram, count);
  }
  return false;
}

export function sanitizeModelAnswer(text: string): { ok: boolean; answer: string } {
  const stripped = text
    .replace(/^(assistant|response|system|user)\s*[:>]\s*/i, '')
    .replace(/\b(assistant|system|user)\s*[:>]\s*/gi, '')
    .trim();
  const words = stripped ? stripped.split(/\s+/) : [];
  if (isGarbage(words, stripped)) return { ok: false, answer: '' };
  return { ok: true, answer: capAnswerWords(stripped) };
}
