export function truncateString(str: string, num: number) {
  if (str.length <= num) {
    return str;
  }
  return str.slice(0, num) + '...';
}

/** The URL if it is an http(s) one: `javascript:` links run in our page. */
export function httpUrl(url: string | undefined | null) {
  return url && /^https?:\/\//i.test(url) ? url : undefined;
}

/** The text with HTML special characters escaped, to put it in markup. */
export function escapeHtml(text: string) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** Lowercase and without accents, so "zurich" finds "Zürich". */
export function foldText(text: string) {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

/** The years a study ran: "2017–2021", or one year when they are the same or only one is known. Null when none is. */
export function yearsRange(from: number | null | undefined, to: number | null | undefined) {
  const start = from ?? to ?? null;
  const end = to ?? from ?? null;
  if (start === null || end === null) return null;
  return start === end ? String(start) : `${start}–${end}`;
}
