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

/**
 * What the Mini App was opened with, if anything: a group's scene links to the bot's main
 * Mini App with its table's name. Telegram puts it in the address and inside the signed
 * data; the server shows a table only to someone seated at it, so this is a request and
 * not a key.
 */
export function startParam(): string {
  if (typeof window === 'undefined' || !window.location) return '';
  try {
    const given =
      new URLSearchParams(window.location.search).get('tgWebAppStartParam') ??
      new URLSearchParams(telegramInitData()).get('start_param') ??
      '';
    return /^[A-Za-z0-9_-]{1,64}$/.test(given) ? given : '';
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
