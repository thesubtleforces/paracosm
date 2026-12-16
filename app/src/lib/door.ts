/**
 * Where a scene's link was opened, and the way out of a browser that is inside another app.
 *
 * A link tapped in a chat opens in that app's own browser. On the maker's phone the first
 * scenes did not load there and did load in the phone's own browser. A scene that is
 * started and never shows a picture costs the game as much as one that plays, so the page
 * looks at where it is before it trades its pass, which is before anything is started.
 *
 * What is here was read from Telegram's own published source on 15 December 2026, and
 * none of it was seen on a phone:
 *
 * - Its browser, on iPhone and on Android, calls itself by the same name as Safari or
 *   Chrome. It cannot be told by that. It does give every page an object of its own,
 *   `TelegramWebviewProxy`, and that is what is looked for.
 * - On iPhone it hands any address that is not a web address to the phone, and Safari
 *   answers to `x-safari-https://` (from iOS 17). On Android it does the same, and Chrome
 *   answers to `googlechrome://navigate?url=`.
 *
 * Where neither works there are still two ways out that need nothing of the app: the link
 * can be copied, and every such browser has "Open in Safari" or "Open in Chrome" in its
 * own menu. The pass stays in the page's address while the page asks, so that menu
 * carries it.
 *
 * Every other app's browser is told by the usual signs: on an iPhone, no "Safari" in its
 * name; on Android, the mark of a web view; or the app's own name.
 *
 * This file is plain arithmetic and words: the page reads the browser, and hands what it
 * read to these.
 */

export type Where = 'browser' | 'telegram' | 'app';
export type Phone = 'ios' | 'android' | 'other';

/** What a page can read of the browser it is in. */
export type Seen = {
  userAgent: string;
  /** Telegram's own object is on the page: its browser, or a Mini App. */
  proxy: boolean;
  /** The browser can receive live video at all. */
  rtc: boolean;
};

export type Place = { where: Where; phone: Phone; can: boolean };

// Apps whose own browsers say who they are.
const APPS = /\b(FBAN|FBAV|FB_IAB|Instagram|Line\/|MicroMessenger|Twitter|Snapchat|LinkedInApp|musical_ly|TikTok|BytedanceWebview|Pinterest|GSA\/)/i;

export function placeOf(seen: Seen): Place {
  const agent = seen.userAgent || '';
  const phone: Phone = /iPhone|iPad|iPod/i.test(agent) ? 'ios' : /Android/i.test(agent) ? 'android' : 'other';
  let where: Where = 'browser';
  if (seen.proxy || /Telegram/i.test(agent)) where = 'telegram';
  else if (APPS.test(agent)) where = 'app';
  // Every real browser on an iPhone has "Safari" in its name, Chrome and Firefox included.
  else if (phone === 'ios' && !/Safari\//i.test(agent)) where = 'app';
  // Android marks a web view that an app has opened.
  else if (phone === 'android' && /; wv\)/.test(agent)) where = 'app';
  return { where, phone, can: seen.rtc };
}

/** Whether the page should stop and ask before it trades its pass. */
export function asksFirst(place: Place): boolean {
  return place.where !== 'browser' || !place.can;
}

/** The name of the browser a phone's own way out leads to. */
export function browserName(phone: Phone): string {
  return phone === 'ios' ? 'Safari' : phone === 'android' ? 'Chrome' : 'your browser';
}

/** A scene's link, whole, with its pass: for handing to another browser. */
export function sceneLink(origin: string, pass: string): string {
  return `${origin.replace(/\/+$/, '')}/walk#${pass}`;
}

/**
 * An address that, opened from inside an app's browser, opens the scene's link in the
 * phone's own browser instead. "" where there is none to try. Only an https link is ever
 * handed on.
 */
export function wayOut(phone: Phone, link: string): string {
  if (!link.startsWith('https://')) return '';
  if (phone === 'ios') return `x-safari-https://${link.slice('https://'.length)}`;
  if (phone === 'android') return `googlechrome://navigate?url=${encodeURIComponent(link)}`;
  return '';
}

/** The words on the page that asks first. */
export function doorWords(place: Place): { title: string; body: string; menu: string } {
  if (place.where === 'browser') {
    return {
      title: 'This browser cannot show a scene',
      body:
        'It cannot receive a moving picture. A current Safari, Chrome, Firefox or Edge can. Nothing has been started yet.',
      menu: '',
    };
  }
  const name = browserName(place.phone);
  const inside =
    place.where === 'telegram' ? 'This is the browser inside Telegram.' : 'This is a browser inside another app.';
  if (place.phone === 'other') {
    return {
      title: 'Open this in your browser',
      body: `${inside} A scene plays best in your own browser. Nothing has been started yet.`,
      menu: 'You can also use this window’s own menu to open the page in your browser.',
    };
  }
  return {
    title: `Open this in ${name}`,
    body: `${inside} A scene plays best in your phone’s own browser, ${name}. Nothing has been started yet.`,
    menu: `You can also use this browser’s own menu, and choose “Open in ${name}”.`,
  };
}

/** What the game is told of where a scene was opened: one of these words, or nothing. */
export function insideOf(place: Place): '' | 'telegram' | 'app' {
  return place.where === 'browser' ? '' : place.where;
}
