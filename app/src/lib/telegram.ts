/**
 * Inside Telegram the web build is a Mini App. Telegram hands it signed data in the
 * address's fragment, which the game's server checks; nothing of Telegram's is loaded.
 */

export function telegramInitData(): string {
  if (typeof window === 'undefined' || !window.location) return '';
  const fragment = window.location.hash.startsWith('#') ? window.location.hash.slice(1) : '';
  try {
    return new URLSearchParams(fragment).get('tgWebAppData') ?? '';
  } catch {
    return '';
  }
}

/** The start code in the address (``/?s=code``), from a card someone passed on. */
export function startCode(): string {
  if (typeof window === 'undefined' || !window.location) return '';
  try {
    const code = new URLSearchParams(window.location.search).get('s') ?? '';
    return /^[A-Za-z0-9_-]{1,64}$/.test(code) ? code : '';
  } catch {
    return '';
  }
}
