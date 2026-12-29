/**
 * What runs a world to step into. On a phone's own build there is nothing here: a scene
 * opens in the browser, and the vendors' code is in the web build alone (oyster.web.ts).
 * The site build and the iPhone check both hold it to that.
 */

import type { Gaze, MomentWords, Way, WorldWords } from './walk';

/** What the game hands a page to join the scene it has started. */
export type WorldGo = { jwt: string; session: string; standin?: boolean };

export type WorldWatch = {
  /**
   * How far it has got: the page has joined the scene ("ready"), its world is being built
   * ("building"), its world is built ("built"), its picture is being opened ("started").
   */
  onStep: (step: 'ready' | 'building' | 'built' | 'started') => void;
  /** The vendor's own short code for something that went wrong ("403005", "WORLD_NOT_READY"). */
  onTrouble: (code: string) => void;
  /**
   * The actions this world says it has, in its own words. They are the vendor's words and
   * are handed on as they came: the page reads them for itself (verbsFrom in walk.ts).
   */
  onVerbs: (verbs: unknown) => void;
  /** The model would not take an action that was pressed: its own short code for why. */
  onRefused: (code: string) => void;
  /** The world ended by itself, or the page lost it. */
  onOver: () => void;
  /**
   * The vendor's name for the place the scene has built or opened. The vendor keeps a
   * built place, and opens it again by this name and no other way.
   */
  onPlace?: (name: string) => void;
  /**
   * A directed scene's own timeline of what it has been told, as its model keeps it: each
   * sentence with the seconds of picture it is shown in. Handed on as it came.
   */
  onTold?: (told: unknown) => void;
};

/** A world being travelled: what the page can ask of it. */
export type Traveller = {
  /** Walk this way, and look that way, until told otherwise. */
  steer: (way: Way, gaze: Gaze) => void;
  /** Hold an action down, or let it go with "". */
  hold: (action: string) => void;
  /** Do one of the world's own actions once. */
  act: (verb: string) => void;
  /** Let everything go: nothing is walked towards, looked at or done. */
  rest: () => void;
  /**
   * A directed scene: tell it, in one sentence, what happens next. True when the scene
   * took the sentence. It is asked only of a scene that is directed.
   */
  direct: (sentence: string) => Promise<boolean>;
  /** Whether a sound track has reached the page for this scene (src/lib/sound.ts). */
  hasSound: () => boolean;
  /** How many sound tracks have come so far: a new one is a new question to the browser. */
  soundNth: () => number;
  /** Turn the scene's sound off, or on again. */
  sound: (on: boolean) => void;
  /**
   * Hold a directed scene still with the model's own pause. It answers once the scene has
   * really stopped, which takes a few seconds: with nothing when it did, or with the
   * vendor's short code for why it would not. The picture is not sent while it is paused.
   */
  pause: () => Promise<string>;
  /** Let a paused scene go on. It answers, the same way, once the picture plays again. */
  resume: () => Promise<string>;
  /**
   * Begin recording the scene as it plays from now, picture and sound, in this browser
   * (src/lib/record.ts). False where the browser cannot record a clip a chat plays.
   */
  record: () => boolean;
  /** Stop recording: the clip, or nothing when none was being recorded. */
  recorded: () => Promise<Blob | null>;
  leave: () => Promise<void>;
};

export type WorldNeeds = {
  go: WorldGo;
  /** A world's words, or a directed scene's: which it is says how the scene is joined. */
  words: WorldWords | MomentWords;
  /** The browser's video element the picture is shown in. */
  video: unknown;
  /** The picture the world opens on, for the case in which the page has to hand it over. */
  still: () => Promise<Blob>;
  watch: WorldWatch;
};

export const CAN_TRAVEL = false;

export async function travel(_needs: WorldNeeds): Promise<Traveller> {
  throw new Error('A scene opens in a browser.');
}
