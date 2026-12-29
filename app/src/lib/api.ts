/**
 * The game's API, as the app sees it. One small client: every screen goes through it.
 *
 * A move is made with an id the app invents. Asking again with the same id returns the
 * same turn, so a lost connection is answered by asking again, never by playing twice.
 */

import type { FrontWords } from './words';
import type { Acted, Beat, Entered, Opened } from './walk';

/**
 * A story's own colours, as the game sends them: each already checked against the others
 * for words that can be read. Absent or null: the app's quiet look.
 */
export type Look = {
  ground: string;
  surface: string;
  line: string;
  text: string;
  muted: string;
  accent: string;
  on_accent: string;
  /** A light page with dark words. */
  light: boolean;
};

export type Choice = {
  key: string;
  /** What kind of thing the hero would be doing ("climb", "talk"). Absent from an older game. */
  kind?: string;
  label: string;
  emoji: string;
  url: string;
  data: string;
  /** The chance in a hundred that it works. Absent or null: it is not rolled for. */
  chance?: number | null;
  /** What it costs if the roll goes against it ("harm", "time"). Empty: nothing. */
  risk?: string;
};

/** A roll as numbers, for the bar: where the die fell on its twenty faces. */
export type Roll = {
  /** What was tried, as the line of the roll says it: "Talk the guard round". Absent from
   *  an older game, which named the strength tested and its chance. */
  what?: string;
  stat: string;
  chance: number;
  rolled: number;
  /** The die as words: "16", or with two dice "16 (the better of 16 and 7)". */
  rolled_text: string;
  /** The lowest face that works cleanly, the hero's skill already counted in. */
  needed: number;
  /** The lowest face that works at all: from here up to `needed` it works at a cost. */
  works_from: number;
  works: boolean;
  verdict: string;
};

export type Reply = {
  kind: 'scene' | 'ending' | 'card' | 'notice' | 'sheet' | 'media' | 'none';
  text: string;
  dice: string;
  /** The same roll as numbers. Absent from an older game, null where nothing was rolled. */
  roll?: Roll | null;
  status: string;
  hint: string;
  say: string;
  pin: string;
  title: string;
  /** Before the first scene of a story built for its player: who they are, where, and
   *  what has brought them here. Empty anywhere else, and absent from an older game. */
  premise?: string;
  goal: string;
  hero: string;
  /** Where the story has just come to: said over the scene. Empty where it has not
   *  moved, and absent from an older game. */
  place?: string;
  /** The words in ``text`` that are the name of someone this scene introduces, where each
   *  is first said, in the order they come. Absent from an older game. */
  named?: string[];
  stats: string;
  /** Under an ending of a story with more than one: how many are found now. */
  endings?: { found: number; of: number; words: string } | null;
  /** Who this scene introduced. Absent from an older game. */
  met?: { name: string; who: string }[];
  round: string;
  aside: boolean;
  toast: string;
  ask: boolean;
  placeholder: string;
  media: string;
  url: string;
  /** A scene: a picture of it is being made. Absent from an older game. */
  pictured?: boolean;
  /**
   * A picture: the scene it is a picture of, by that scene's place in the order. 0 or
   * absent: a piece that is of no one scene, or one from an older game.
   */
  of?: number;
  /** One of the app's own screens that says this better than a card can: "plans". */
  open: string;
  choices: Choice[];
};

export type Turn = {
  id: string;
  seq?: number;
  status: 'done' | 'pending' | 'stale' | 'refused';
  at?: number;
  progress?: string;
  reply?: Reply;
};

export type Home = {
  version: string;
  player: {
    new: boolean;
    stories_finished: number;
    plan: string;
    founder: number | null;
    linked: string[];
  };
  open: Summary | null;
  worlds: World[];
  daily: { serial: string; chapter: number; title: string; begun: boolean; finished: boolean } | null;
  news: { title: string; kind: string; at: number }[];
  last_seq: number;
  /** What the shelf says, in order: the Game Master's greeting, what the stories are
   *  (``shelf``: the line before them, which also asks for one to be chosen), the age
   *  line. ``word`` goes under the name. ``shelf`` and ``word`` are absent from an older
   *  game. */
  words: {
    welcome: string;
    adults: string;
    shelf?: string;
    word?: string;
    /** Choosing who to play. ``line``, ``best`` and ``begin`` have a blank each for the
     *  app to fill: ``{count}``, ``{stat}``, ``{name}``. Absent from an older game. */
    hero?: {
      ask: string;
      line: string;
      best: string;
      begin: string;
      /** For a hero of the player's own: the mark on their tile, the line that opens a box
       *  to write in, and the box's own words. Absent from an older game. */
      yours?: string;
      write?: string;
      write_again?: string;
      make?: string;
      /** Whether the button above says "I am 18 or over" for this player. */
      agree?: boolean;
      write_ask?: string;
      placeholder?: string;
    };
  };
};

/** A story on the shelf. */
export type World = {
  id: string;
  title: string;
  /** Who the player is in it, what they must do and what is at stake. */
  pitch: string;
  /** The story's own two lines, which have already begun it: shown under its name. Absent
   *  from an older game, and empty for a story that has none. */
  hook?: string;
  genre?: string;
  emoji: string;
  art: string;
  /** What the shelf's own button for it sends. It names nobody: the story begins as the
   *  first of its heroes. Used for a story with one hero, and by an app too old to ask. */
  data: string;
  /** Who can be played in it. Absent from an older game: the story begins at one tap. */
  heroes?: Playable[];
  /** The story's own colours, worn while a hero is chosen. */
  look?: Look | null;
};

/** One of a story's ready heroes, to choose between before it begins. */
export type Playable = {
  name: string;
  concept: string;
  /** How they look, in a sentence: read out in place of the face. */
  look: string;
  /** The one thing they do best, as it is written: "Wits". */
  best: string;
  /** The same in a sentence, with what that strength is in plain words: "Mira is best at
   *  Wits: sharp eyes, quick thinking." Absent from an older game. */
  means?: string;
  /** Where their face is, or an empty string for a hero whose face was never drawn. */
  face: string;
  /** What choosing them sends: the story begins with them in it. It always names them,
   *  the first as much as any other. */
  data: string;
  /** True of a hero of the player's own, made from a sentence they wrote. They stand
   *  last. Where their plan draws faces they have one, kept for them alone (its address
   *  is one of the game's kept pictures, asked for with their sign-in). */
  own?: boolean;
  /** True while that face is still being drawn: worth looking at the shelf again. */
  coming?: boolean;
};

export type Summary = {
  title: string;
  goal: string;
  status: string;
  turn: number;
  form: string;
  place: string;
  /** The story's own colours. Absent from an older game; null: the quiet look. */
  look?: Look | null;
};

/** One ending a player has found, as the passport draws it: in the arch of its story. */
export type FoundEnding = {
  world: string;
  story: string;
  /** The ending's own name. */
  title: string;
  turns: number;
  /** The story's picture, where it has one. */
  art: string;
  look: Look | null;
};

/** A story finished once, with endings still to find. Tapping it begins it again. */
export type Unfound = { world: string; story: string; left: number; data: string; art: string; look: Look | null };

export type PassportView = {
  founder: number | null;
  found: number;
  of: number;
  endings: FoundEnding[];
  unfound: Unfound[];
  /** One thing from each story finished, the newest first, in its story's own colours. */
  keepsakes: { item: string; story: string; art?: string; look?: Look | null }[];
  /** A place for each story on the shelf that nothing has been kept from yet. An older game sends none. */
  to_keep?: { story: string; art?: string; look?: Look | null }[];
  /** What the screen says, in the game's own words. */
  words: {
    line: string;
    count: string;
    not_yet: string;
    kept: string;
    /** What a keepsake is, under that heading. An older game does not say. */
    kept_how?: string;
    /** Under a place nothing is in yet. */
    kept_none?: string;
    /** With ``{title}`` where the story's name goes. */
    kept_from: string;
    carried: string;
    empty: string;
    founder: string;
  };
};

export type Hero = {
  name: string;
  concept: string;
  hp: number;
  hp_max: number;
  conditions: string[];
  stats: Record<string, number>;
  /** The same five as lines to read: what comes most easily first, each with what it is in
   *  plain words. Absent from an older game, which sends the numbers alone. */
  strengths?: { stat: string; value: number; what: string }[];
  inventory: string[];
  mine: boolean;
  /** Their face, where they are one of the story's ready heroes and it was drawn; and
   *  how they look, in a sentence. Both absent from an older game. */
  face?: string;
  look?: string;
};

export type TableView = {
  story:
    | (Summary & {
        stakes: string;
        saga: string;
        chapter: {
          n: number;
          of: number;
          title: string;
          objectives: { label: string; done: number; total: number }[];
        };
        /** ``words`` is the clock as the game says it. Absent from an older game. */
        clock: { left: number; unit: string; until: string; words?: string } | null;
        here: string;
        places: string[];
        /** The story's map, where its plan lists its places. Absent from an older game. */
        map?: StoryMap | null;
        recap: string[];
        ended: boolean;
        party: boolean;
      })
    | null;
  heroes?: Hero[];
  /** Who the story has introduced so far, in the order met. Absent from an older game. */
  people?: Person[];
  /** What the screen says, in the game's own words. Absent from an older game. */
  words?: { strengths?: string };
};

/** A story's map: where its plan's places lie, and which of them it has come to. */
export type StoryMap = {
  /** The picture of all its places, where one was drawn. Empty: none. */
  art: string;
  places: MapPlace[];
  found: number;
  of: number;
  /** How many have been found, in the game's own words. */
  words: string;
  /** Where the story is now, in the game's own words. Empty where a scene names nowhere. */
  here: string;
};

export type MapPlace = {
  /** Where it lies, as shares of the picture's width and height. */
  x: number;
  y: number;
  found: boolean;
  /** What it is called: told only of a place the story has come to. */
  name?: string;
  /** Whether the story is there now. */
  here?: boolean;
};

/** Someone a story has introduced. Nobody it has not is ever told of. */
export type Person = {
  /** What the story calls them. */
  name: string;
  /** Who they are, in the story's own words. */
  who: string;
  /** Where they were met, in words. Empty for a story begun before that was kept. */
  where: string;
  /** Their face's address, where there is one to show. */
  face: string;
};

/** What the Plans screen is told: where the player stands, and what there is to buy. */
export type PlansView = {
  selling: boolean;
  may_buy_plan: boolean;
  sandbox: boolean;
  /** The name this player buys under at the store, and the store's public key for the app. */
  store_user: string;
  sdk_key: string;
  held: { plan: string; name: string; source: string; platform: string; state: string; date: string } | null;
  lines: string[];
  plans: { id: string; key: string; name: string; rank: number; usd: number; apple: string; blurb: string }[];
  extras: { id: string; name: string; usd: number; apple: string; about: string }[];
  manage: string;
  words: string;
};

/**
 * Notifications on this phone. ``open``: the game tells phones anything at all.
 * ``on``: this phone has said where it can be told. ``reminders``: the player asked to be
 * reminded of a story left waiting.
 */
export type PushState = { open: boolean; on: boolean; reminders: boolean };

/** What the site's front page is told, signed in or not: where the game can be played. */
export type Site = {
  version: string;
  telegram: string;
  ios: string;
  devices: boolean;
  /** Who sells the game and how to write to them, as the terms give it. */
  legal?: { contact?: string; seller?: string; draft?: boolean };
  /** What the front page says, from the game's own catalogue. Absent from an older game. */
  words?: Partial<FrontWords>;
};

/** One of the terms and notices, with the seller's own details filled in by the game. */
export type LegalText = { name: string; title: string; markdown: string; version: string; draft: boolean };

export type Move =
  | { kind: 'start'; payload?: string }
  | { kind: 'tap'; data: string }
  | { kind: 'text'; text: string }
  | { kind: 'command'; name: string; text?: string };

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

export const APP_VERSION = '1.0.0';
const POLL_MS = 1200;
const POLL_TRIES = 40;

/** How far a scene's page has got, as it is sent: left out when there is nothing to say. */
function placed(at: string, why: string): { at?: string; why?: string } {
  return { ...(at ? { at } : {}), ...(at && why ? { why } : {}) };
}

/** One thing the game may ask back about a sentence, and what to send to answer so. */
export type HeroAsk = { label: string; answer: string };

/** What the game says to a sentence about a hero: the hero, or nobody and why, and
 *  perhaps a question of its own with its answers (an older game sends none). */
export type HeroAnswer = { hero: Playable | null; words: string; ask?: HeroAsk[] };

export function newId(): string {
  const bytes = new Uint8Array(12);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export class Api {
  token = '';

  constructor(
    readonly base: string,
    private readonly fetcher: typeof fetch = (...args) => fetch(...args),
    private readonly wait: (ms: number) => Promise<void> = (ms) =>
      new Promise((resolve) => setTimeout(resolve, ms)),
  ) {}

  /** A picture's address: the game's own are relative to it, a vendor's are whole. */
  absolute(url: string): string {
    return url.startsWith('/') ? this.base + url : url;
  }

  private async call<T>(method: string, path: string, body?: unknown): Promise<{ status: number; body: T }> {
    let response: Response;
    try {
      response = await this.fetcher(this.base + path, {
        method,
        headers: {
          'Content-Type': 'application/json',
          'X-App-Version': APP_VERSION,
          ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0, 'offline', 'The game cannot be reached just now. Check your connection.');
    }
    let parsed: unknown = null;
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
    if (!response.ok) {
      const failed = (parsed ?? {}) as { error?: string; message?: string };
      throw new ApiError(response.status, failed.error ?? 'failed', failed.message ?? 'Something went wrong.');
    }
    return { status: response.status, body: parsed as T };
  }

  async signInDevice(install: string, source = ''): Promise<{ token: string; new: boolean }> {
    const { body } = await this.call<{ token: string; new: boolean }>('POST', '/v1/session/device', {
      install,
      source,
    });
    this.token = body.token;
    return body;
  }

  async signInTelegram(initData: string): Promise<{ token: string; new: boolean }> {
    const { body } = await this.call<{ token: string; new: boolean }>('POST', '/v1/session/telegram', {
      init_data: initData,
    });
    this.token = body.token;
    return body;
  }

  async home(): Promise<Home> {
    return (await this.call<Home>('GET', '/v1/home')).body;
  }

  async site(): Promise<Site> {
    return (await this.call<Site>('GET', '/v1/site')).body;
  }

  async legal(name: string): Promise<LegalText> {
    return (await this.call<LegalText>('GET', `/v1/legal/${encodeURIComponent(name)}`)).body;
  }

  /** The player's own table, or a group's (``at``) if they are seated at it. */
  /** The passport as arches to draw. An older game has no such address: a 404. */
  async passport(): Promise<PassportView> {
    return (await this.call<PassportView>('GET', '/v1/passport')).body;
  }

  async table(at = ''): Promise<TableView> {
    const where = at ? `?at=${encodeURIComponent(at)}` : '';
    return (await this.call<TableView>('GET', `/v1/table${where}`)).body;
  }

  /**
   * What the game has said since the last turn the app has. ``look`` is the colours of the
   * story at the table now: absent from an older game, null for the quiet look. ``art`` is
   * that story's picture, where it has one.
   */
  async feed(after: number): Promise<{
    turns: Turn[];
    last_seq: number;
    look?: Look | null;
    art?: string;
    /** The faces of those the story has met, by the name it knows each by. */
    faces?: Record<string, string>;
    /**
     * The time by the game's own clock, which each turn's `at` was read from: how long
     * ago a scene was told, whatever this device's clock says. Absent from an older game.
     */
    now?: number;
  }> {
    type Feed = { turns: Turn[]; last_seq: number; look?: Look | null; art?: string; now?: number };
    return (await this.call<Feed>('GET', `/v1/feed?after=${after}`)).body;
  }

  async link(code: string): Promise<void> {
    await this.call('POST', '/v1/link', { code });
  }

  /**
   * Make a hero of the player's own from a sentence they wrote. Answers with the hero, or
   * with nobody and the Game Master's word on why not.
   */
  async describeHero(sentence: string, agree: boolean = false, id: string = newId()): Promise<HeroAnswer> {
    // A move like any other: it has an id of its own, so that one request sent twice
    // makes one hero. ``agree`` says the button pressed was the one that says "I am 18
    // or over", which the game shows to whoever has yet to say so.
    const asked = { id, sentence, agree };
    return (await this.call<HeroAnswer>('POST', '/v1/hero', asked)).body;
  }

  /**
   * Answer what the game asked back about a sentence (``HeroAnswer.ask``): one of the
   * answers it offered, as it named them.
   */
  async answerHero(answer: string, id: string = newId()): Promise<HeroAnswer> {
    return (await this.call<HeroAnswer>('POST', '/v1/hero', { id, answer })).body;
  }

  /** What to hand Apple, so that its answer is good for this install alone. */
  async appleNonce(): Promise<string> {
    return (await this.call<{ nonce: string }>('GET', '/v1/session/nonce')).body.nonce;
  }

  /**
   * Keep this account with an Apple ID, or find the one an Apple ID already keeps.
   * ``stories`` says whether that account's stories are on this phone now ("here"), or
   * whether this phone keeps its own ("apart").
   */
  async signInApple(identityToken: string): Promise<{ kept: boolean; found: boolean; stories?: string }> {
    return (
      await this.call<{ kept: boolean; found: boolean; stories?: string }>('POST', '/v1/session/apple', {
        identity_token: identityToken,
      })
    ).body;
  }

  /** Tell the game what the phone says of its holder's age. Under 18, the account stops. */
  async ageSignal(lower: number): Promise<{ adult: boolean; message: string }> {
    return (await this.call<{ adult: boolean; message: string }>('POST', '/v1/session/age', { lower })).body;
  }

  async pushState(): Promise<PushState> {
    return (await this.call<PushState>('GET', '/v1/push')).body;
  }

  /** This phone may be told: here is where. ``reminders`` asks for those in the same breath. */
  async pushOn(address: string, reminders = false): Promise<PushState> {
    return (await this.call<PushState>('POST', '/v1/push', { address, reminders })).body;
  }

  async pushOff(): Promise<PushState> {
    return (await this.call<PushState>('POST', '/v1/push/off', {})).body;
  }

  async plans(): Promise<PlansView> {
    return (await this.call<PlansView>('GET', '/v1/plans')).body;
  }

  /** Something was bought or restored: the game asks the store now, and says where things stand. */
  async storeSync(): Promise<PlansView> {
    return (await this.call<PlansView>('POST', '/v1/store/sync', {})).body;
  }

  // -- a scene being stepped into. Its page is nobody's session: what it holds is a pass,
  // then the token the pass was traded for, which goes in the body and never as a header.

  /** Trade a pass for the page's own token and the scene's words. Works once. */
  async walkOpen(pass: string): Promise<Opened> {
    return (await this.call<Opened>('POST', '/v1/walk/open', { pass })).body;
  }

  /**
   * Ask for the scene to begin: told to go, or to wait and how many are ahead. The page
   * says which kinds of scene it can show (``can``, from src/lib/walk.ts), so that a page
   * from before the game's last update is turned away before anything is started. The
   * list is the caller's to hand over: this file is loaded by every page, and the scene's
   * own code is loaded by one.
   */
  async walkEnter(token: string, can: readonly string[], inside: '' | 'telegram' | 'app' = ''): Promise<Entered> {
    // ``in``: the page was opened in a browser inside another app. The game writes it
    // beside the scene, so that its maker can see where scenes do and do not play.
    const where = inside ? { in: inside } : {};
    return (await this.call<Entered>('POST', '/v1/walk/enter', { token, can, ...where })).body;
  }

  /**
   * The picture a world opens on, for the page that holds the scene: asked for only when
   * the page has to hand it to the model itself.
   */
  async walkStill(token: string): Promise<Blob> {
    let response: Response;
    try {
      response = await this.fetcher(`${this.base}/v1/walk/still`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-App-Version': APP_VERSION },
        body: JSON.stringify({ token }),
      });
    } catch {
      throw new ApiError(0, 'offline', 'The game cannot be reached just now. Check your connection.');
    }
    if (!response.ok) throw new ApiError(response.status, 'failed', 'The scene has no picture to open on.');
    return response.blob();
  }

  /**
   * Say the page is still there, whether its picture is moving, and how far it has got:
   * a step from a fixed list, and the vendor's own short code for whatever is in the way.
   */
  async walkBeat(token: string, live: boolean, at = '', why = '', did = '', place = ''): Promise<Beat> {
    // ``place``: the vendor's name for the place the scene built, which only its page
    // hears. Handed on, a later start of the same scene can open it with nothing built.
    const said = { token, live, ...placed(at, why), ...(did ? { did } : {}), ...(place ? { place } : {}) };
    return (await this.call<Beat>('POST', '/v1/walk/beat', said)).body;
  }

  /**
   * One of a directed scene's acts was tapped: which, by its place in the list the page
   * was given. The game answers with the act that stands (the first one it was told) and
   * how long that act has to play. The page tells the game before it tells the scene.
   */
  async walkAct(token: string, deed: number): Promise<Acted> {
    return (await this.call<Acted>('POST', '/v1/walk/act', { token, deed })).body;
  }

  /**
   * Hand the game the clip this browser recorded of a directed scene's act: the file
   * itself, by the page's own token. True when the game has sent it on to the player's
   * chat. Anything else (no chat to send it to, a file the game cannot use, no way
   * through) is simply no clip.
   */
  async walkClip(token: string, clip: Blob): Promise<boolean> {
    try {
      const response = await this.fetcher(`${this.base}/v1/walk/clip`, {
        method: 'POST',
        headers: { 'Content-Type': 'video/mp4', Authorization: `Bearer ${token}`, 'X-App-Version': APP_VERSION },
        body: clip,
      });
      return ((await response.json()) as { kept?: unknown }).kept === true;
    } catch {
      return false;
    }
  }

  /** The page is leaving, or has given up. It says where it had got to, and what its
   *  buttons did. */
  async walkLeave(token: string, at = '', why = '', did = '', place = ''): Promise<void> {
    const said = { token, ...placed(at, why), ...(did ? { did } : {}), ...(place ? { place } : {}) };
    await this.call('POST', '/v1/walk/leave', said);
  }

  /**
   * Make a move and wait for its turn. While the game is still writing, it is asked again
   * for the same id until the turn is there. ``onProgress`` hears what it says meanwhile.
   */
  async move(move: Move, onProgress?: (text: string) => void, id: string = newId()): Promise<Turn> {
    let turn = (await this.call<Turn>('POST', '/v1/turns', { id, ...move })).body;
    for (let tries = 0; turn.status === 'pending' && tries < POLL_TRIES; tries += 1) {
      if (turn.progress && onProgress) onProgress(turn.progress);
      await this.wait(POLL_MS);
      turn = (await this.call<Turn>('GET', `/v1/turns/${id}`)).body;
    }
    return turn;
  }
}
