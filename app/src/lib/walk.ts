/**
 * A scene to step into: the parts of its page that are plain arithmetic and words.
 *
 * There are three kinds of scene, by the kind of model that runs them, and the game says
 * which a scene is when its pass is traded.
 *
 * A *world* (HappyOyster Adventure) is built once, from one paragraph and one picture, and
 * then walked, looked about and acted in. The page sends it a direction to walk in, a
 * direction to look in and an action, and nothing is rewritten as the player moves.
 *
 * A *directed* scene (HappyOyster Directing) is built the same way, and is not steered: it
 * is a moment that waits, and the acts its player may tap. A tap is told to the game, and
 * then the page sends the scene one sentence for it, and the scene shows it done.
 *
 * A picture *kept moving by its words* (the first model) is built by the engine in layers
 * (who stands where, how the frame holds them, how they stand, how they walk, and a
 * clause for each thing that can be made to happen). The page puts them together again
 * each time the player moves, exactly as the engine does
 * (engine/src/paracosm/media/walk_scene.py), so that the words the model reads always
 * match what it is being asked to show.
 */

/**
 * The kinds of scene this page can show. The page says so when it asks for a scene to
 * begin, and the web build says so in a file of its own (can.json, written from this line
 * by scripts/site.sh). A page from before a kind existed is turned away by the game
 * before anything is started.
 */
export const CAN = ['keys', 'world', 'directed'] as const;

export type Act = { label: string; clause: string };

export type SceneWords = {
  base: string;
  camera: { still: string; moving: string };
  idle: string;
  travel: string;
  acts: Act[];
};

/** A world's own words: the one paragraph it is built from, and the view it is seen in. */
export type WorldWords = { prompt: string; perspective: string };

/**
 * A directed scene's own words: the one paragraph its opening shot is built from, and how
 * the game's settings have it filmed, in the model maker's own words.
 */
export type MomentWords = { prompt: string; layout: string; narrative: string; resolution: string };

/** One act a directed scene's player may tap: its button's words, and the sentence sent. */
export type Deed = { label: string; does: string };

/**
 * What a directed scene puts to its player: what it asks, and the acts to choose between.
 * ``story`` says the scene is a story's last decision: the act tapped there is the player's
 * answer, and the story goes on from it where it is told. ``pause`` says the moment is to be
 * held by the model's own pause, which the page asks for, and not by its words alone.
 * ``clip`` says the page is to record the act, and hand the clip to the game to send on.
 */
export type Tap = { asks: string; deeds: Deed[]; story: boolean; pause: boolean; clip: boolean };

export const MOST_DEEDS = 4;

/**
 * What the game said may be tapped, if it said so in the shape the page shows: two to
 * four acts, each with words for its button and a sentence for the scene. Anything else
 * is no acts at all, and the page then says the scene cannot be played.
 */
export function tapFrom(said: unknown): Tap | null {
  const given = (said ?? {}) as {
    asks?: unknown;
    deeds?: unknown;
    story?: unknown;
    hold?: unknown;
    clip?: unknown;
  };
  const listed = Array.isArray(given.deeds) ? given.deeds : [];
  const deeds: Deed[] = [];
  for (const one of listed as { label?: unknown; does?: unknown }[]) {
    const label = typeof one?.label === 'string' ? one.label.trim() : '';
    const does = typeof one?.does === 'string' ? one.does.trim() : '';
    if (!label || label.length > 80 || !does || does.length > 400) return null;
    deeds.push({ label, does });
  }
  if (deeds.length < 2 || deeds.length > MOST_DEEDS) return null;
  const asks = typeof given.asks === 'string' ? given.asks.trim().slice(0, 200) : '';
  return {
    asks,
    deeds,
    story: given.story === true,
    pause: given.hold === 'pause',
    clip: given.clip === true,
  };
}

/**
 * The one thing there is to do in a world, taken from how its story ended: a line that
 * says where to go and what to do there, and what the button for it reads. The owner
 * stepped into a scene and "could look and move around, but nothing happened and there was
 * no reason to stay": a world had been a place and nothing else.
 */
export type Aim = { line: string; label: string };

/** What the game said there is to do, if it said so in the shape the page shows. */
export function aimFrom(said: unknown): Aim | null {
  const given = (said ?? {}) as { line?: unknown; label?: unknown };
  const line = typeof given.line === 'string' ? given.line.trim() : '';
  const label = typeof given.label === 'string' ? given.label.trim() : '';
  if (!line || line.length > 120 || !label || label.length > 32) return null;
  return { line, label };
}

type OpenedAny = { token: string; title: string; seconds: number; model: string };

/** What a pass is traded for: the page's own token, and what it needs to show the scene. */
export type OpenedKeys = OpenedAny & { kind?: 'keys'; scene: SceneWords };
export type OpenedWorld = OpenedAny & { kind: 'world'; scene: WorldWords; aim?: unknown };
export type OpenedDirected = OpenedAny & { kind: 'directed'; scene: MomentWords; tap?: unknown };
/** A scene whose place is built once at the model's maker: walked, or directed. */
export type OpenedBuilt = OpenedWorld | OpenedDirected;
export type Opened = OpenedKeys | OpenedBuilt;

export function isWorld(opened: Opened): opened is OpenedWorld {
  return opened.kind === 'world';
}

export function isDirected(opened: Opened): opened is OpenedDirected {
  return opened.kind === 'directed';
}

export function isBuilt(opened: Opened): opened is OpenedBuilt {
  return isWorld(opened) || isDirected(opened);
}

export type Entered =
  | {
      status: 'go';
      jwt: string;
      session: string;
      model: string;
      seconds: number;
      left: number;
      kind?: string;
      /** Set by a game run for its own tests: there is no vendor behind the scene. */
      standin?: boolean;
    }
  | { status: 'wait'; ahead: number; again_in: number };

export type Beat = {
  status: 'live' | 'over' | 'ready';
  left: number;
  /** The game's own words for why a scene is over, where it has any: a story's decision
   *  that was answered where the story is told, with its scene still open. */
  said?: string;
};

/** What the game says of a tapped act: which one stands, and how long it has to play. */
export type Acted = { status: 'live'; deed: number; left: number };

/**
 * How far a scene's page has got, in the order it gets there: it is joining the scene at
 * the vendor; it has joined; the model has its picture and its words (the first kind), or
 * its world is being built and then is built (a world); the model has begun; a picture of
 * real size is on the page. The page tells the game which, so that a scene which never
 * plays can be placed afterwards: the game writes down a step from this list and nothing
 * else a page says of itself.
 */
export const STEPS = ['join', 'ready', 'armed', 'building', 'built', 'started', 'picture'] as const;
export type Step = (typeof STEPS)[number];

/** The vendor's own short code for what went wrong ("UNAUTHORIZED", "no_image"). */
const CODE = /^[A-Za-z0-9_.:-]{1,40}$/;

/**
 * The short code an error carries, if it carries one that is safe to pass on. An error's
 * own sentence is never passed on: it is free text, and may hold an address or a token.
 */
export function codeOf(error: unknown): string {
  const found = (error as { code?: unknown } | null | undefined)?.code;
  return typeof found === 'string' && CODE.test(found) ? found : '';
}

/**
 * Said to the game when a page had to build its world itself, because the model knew of
 * none when the page joined: the game's own word to build it, sent as the scene was
 * started, had not been taken. The game's maker is told so wherever the scene is listed.
 */
export const BUILT_BY_PAGE = 'built_by_page';

/**
 * The code a page holds for the game after hearing one more. The newest trouble is what is
 * said, and "the page built the world itself" stays in front of whatever comes after it,
 * so that a later trouble does not hide it: "built_by_page:403005".
 */
export function whyAfter(was: string, heard: unknown): string {
  const code = codeOf({ code: typeof heard === 'number' ? String(heard) : heard });
  if (!code) return was;
  const built = was === BUILT_BY_PAGE || was.startsWith(`${BUILT_BY_PAGE}:`);
  if (code === BUILT_BY_PAGE) return built ? was : BUILT_BY_PAGE;
  return built ? `${BUILT_BY_PAGE}:${code}`.slice(0, 40) : code;
}

/** What the vendor's model has said of itself so far. */
export type ModelSays = { hasImage: boolean; hasPrompt: boolean; started: boolean };

export const SAYS_NOTHING: ModelSays = { hasImage: false, hasPrompt: false, started: false };

/**
 * Read one of the model's messages into what is known of it. The model will not begin
 * until it has taken in both its picture and its words, and it says when it has: on
 * joining ("state"), and each time either arrives ("conditions_ready"). A page that tells
 * it to begin before then is refused, so the page waits for these.
 */
export function readModel(type: string, data: unknown, was: ModelSays): ModelSays {
  const said = (data && typeof data === 'object' ? data : {}) as Record<string, unknown>;
  switch (type) {
    case 'state':
      return {
        hasImage: said.has_image === true,
        hasPrompt: said.has_prompt === true,
        started: said.started === true || said.running === true,
      };
    case 'conditions_ready':
      return { ...was, hasImage: said.has_image === true, hasPrompt: said.has_prompt === true };
    case 'image_accepted':
      return { ...was, hasImage: true };
    case 'prompt_accepted':
      return { ...was, hasPrompt: true };
    case 'generation_started':
    case 'chunk_complete':
      return { hasImage: true, hasPrompt: true, started: true };
    case 'generation_reset':
      return SAYS_NOTHING;
    default:
      return was;
  }
}

const STOPPED: Record<Step | '', string> = {
  '': 'It stopped before this page could join the scene.',
  join: 'It stopped while this page was joining the scene.',
  ready: 'This page joined the scene, and the scene never said it had its picture.',
  armed: 'The scene had its picture and its words, and would not begin.',
  building: 'This page joined the scene, and its world was still being built when it stopped.',
  built: 'The world was built, and its picture was never opened.',
  started:
    'The scene began, and its picture did not reach this page. That is usually the network this device is on: another one (mobile data in place of Wi-Fi, or the other way round) often carries it.',
  picture: '',
};

/** Where a scene that did not start had got to, in words that can be read out to someone. */
export function stoppedAt(step: Step | '', why: string): string {
  const words = STOPPED[step];
  if (!words) return '';
  return why && CODE.test(why) ? `${words} Code: ${why}.` : words;
}

/** The vendor's model stops reading at about 2,000 characters. */
export const MAX_PROMPT = 1900;

/** The pass in a page's address, after the `#`. Anything that is not one is no pass. */
export function passFrom(hash: string): string {
  const found = hash.startsWith('#') ? hash.slice(1) : hash;
  return /^[A-Za-z0-9_-]{16,80}$/.test(found) ? found : '';
}

/**
 * Whether what a video element holds is the scene's picture. When a picture's connection
 * fails, a browser shows a black frame two pixels square in its place and reports that it
 * is "playing". Seen on a real run: the page took that for the scene having begun.
 */
export const SMALLEST_PICTURE = 64;

export function isPicture(video: { videoWidth?: number; videoHeight?: number } | null | undefined): boolean {
  return (video?.videoWidth ?? 0) >= SMALLEST_PICTURE && (video?.videoHeight ?? 0) >= SMALLEST_PICTURE;
}

/**
 * Whether the vendor's word that it has begun is the scene having begun. Where there is a
 * picture to look at (a browser), it is not: on a connection that cannot carry the picture
 * the vendor's word may still arrive, and only the picture itself is believed. Where the
 * picture is stood in for, the word is all there is.
 */
export function wordCounts(platform: string, video: Parameters<typeof isPicture>[0]): boolean {
  return platform !== 'web' || isPicture(video);
}

/** A canvas, as far as keeping a frame on it goes. */
export type Frame = {
  width: number;
  height: number;
  getContext: (kind: '2d') => { drawImage: (from: unknown, x: number, y: number) => void } | null;
};

/**
 * Keep the picture as it is this moment, on a canvas of its own size: what is shown while
 * a paused scene sends no picture. False when there is no picture to keep, and the canvas
 * is then left holding the last one there was.
 */
export function keepFrame(video: Parameters<typeof isPicture>[0], canvas: Frame | null | undefined): boolean {
  if (!isPicture(video)) return false;
  const picture = video as { videoWidth: number; videoHeight: number };
  try {
    // No canvas, one that cannot be drawn on, a picture that cannot be read: whatever
    // fails here, nothing was kept.
    const sheet = canvas as Frame;
    const pen = sheet.getContext('2d') as NonNullable<ReturnType<Frame['getContext']>>;
    // Setting a canvas's size wipes it, so it is set only when it is not the picture's.
    if (sheet.width !== picture.videoWidth) sheet.width = picture.videoWidth;
    if (sheet.height !== picture.videoHeight) sheet.height = picture.videoHeight;
    pen.drawImage(picture, 0, 0);
    return true;
  } catch {
    return false;
  }
}

/**
 * Hand a video element its stream, once. Handing it the same stream again makes a browser
 * load it afresh, which shows as the picture catching every time the page redraws: and
 * the page redraws each second, to count the time down.
 */
export function showIn(video: { srcObject: unknown } | null | undefined, stream: unknown): void {
  if (video && stream && video.srcObject !== stream) video.srcObject = stream;
}

/** The one string the model reads, for a moment of play. */
export function compose(scene: SceneWords, moving: boolean, held: number[] = []): string {
  const parts = [scene.base, moving ? scene.camera.moving : scene.camera.still, moving ? scene.travel : scene.idle];
  for (const index of held) {
    const act = scene.acts[index];
    if (act) parts.push(act.clause);
  }
  return parts.join(' ').slice(0, MAX_PROMPT);
}

/** Seconds as a clock reads them: 85 is "1:25". */
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/** Words from the game or a vendor, as a sentence: with its capital and its full stop. */
export function asSentence(text: string, otherwise: string): string {
  const trimmed = text.trim();
  if (!trimmed) return otherwise;
  const capital = trimmed[0].toUpperCase() + trimmed.slice(1);
  return /[.!?]$/.test(capital) ? capital : `${capital}.`;
}

// -- a world: walking, looking and acting ------------------------------------------------------

/** A direction to walk in. The words are the model's own. */
export type Way =
  | 'Front'
  | 'Back'
  | 'Left'
  | 'Right'
  | 'Front_Left'
  | 'Front_Right'
  | 'Back_Left'
  | 'Back_Right'
  | 'None';

/** A direction to look in. */
export type Gaze =
  | 'Mouse_Up'
  | 'Mouse_Down'
  | 'Mouse_Left'
  | 'Mouse_Right'
  | 'Mouse_Up_Left'
  | 'Mouse_Up_Right'
  | 'Mouse_Down_Left'
  | 'Mouse_Down_Right'
  | 'None';

// Round a circle, an eighth of a turn at a time, from "to the right" against the clock.
const WAYS: Way[] = ['Right', 'Front_Right', 'Front', 'Front_Left', 'Left', 'Back_Left', 'Back', 'Back_Right'];
const GAZES: Gaze[] = [
  'Mouse_Right',
  'Mouse_Up_Right',
  'Mouse_Up',
  'Mouse_Up_Left',
  'Mouse_Left',
  'Mouse_Down_Left',
  'Mouse_Down',
  'Mouse_Down_Right',
];

/** How far a thumb must move from where it came down before it means anything, in pixels. */
export const DEAD = 14;

/** Which eighth of the circle a thumb has moved into, or -1 while it is near where it came down. */
function eighth(dx: number, dy: number, dead: number): number {
  if (Math.hypot(dx, dy) < dead) return -1;
  // A screen counts down the page; "forward" and "up" are towards its top.
  const turn = Math.round(Math.atan2(-dy, dx) / (Math.PI / 4));
  return (turn + 8) % 8;
}

/** The direction a thumb on the walking stick means: up the screen is forward. */
export function wayFrom(dx: number, dy: number, dead = DEAD): Way {
  const slot = eighth(dx, dy, dead);
  return slot < 0 ? 'None' : WAYS[slot];
}

/** The direction a thumb on the looking stick means. */
export function gazeFrom(dx: number, dy: number, dead = DEAD): Gaze {
  const slot = eighth(dx, dy, dead);
  return slot < 0 ? 'None' : GAZES[slot];
}

const MOVE_KEYS: Record<string, Way> = { w: 'Front', s: 'Back', a: 'Left', d: 'Right' };
const MOVE_PAIRS: Record<string, Way> = {
  'a+w': 'Front_Left',
  'd+w': 'Front_Right',
  'a+s': 'Back_Left',
  'd+s': 'Back_Right',
};
const LOOK_KEYS: Record<string, Gaze> = {
  arrowup: 'Mouse_Up',
  arrowdown: 'Mouse_Down',
  arrowleft: 'Mouse_Left',
  arrowright: 'Mouse_Right',
};
const LOOK_PAIRS: Record<string, Gaze> = {
  'arrowleft+arrowup': 'Mouse_Up_Left',
  'arrowright+arrowup': 'Mouse_Up_Right',
  'arrowdown+arrowleft': 'Mouse_Down_Left',
  'arrowdown+arrowright': 'Mouse_Down_Right',
};

/**
 * What the keys held on a keyboard mean together, as the vendor's own example reads them:
 * the key pressed last wins, and becomes a diagonal when it pairs with another still held.
 * ``held`` is in the order the keys went down.
 */
function together<T extends string>(held: string[], alone: Record<string, T>, pairs: Record<string, T>): T | 'None' {
  if (held.length === 0) return 'None';
  const last = held[held.length - 1];
  for (let index = held.length - 2; index >= 0; index -= 1) {
    const pair = pairs[[held[index], last].sort().join('+')];
    if (pair) return pair;
  }
  return alone[last] ?? 'None';
}

/** The key a keyboard event names, as the tables above name it, or "" for any other. */
export function keyOf(key: string): string {
  const low = key.toLowerCase();
  if (low in MOVE_KEYS || low in LOOK_KEYS) return low;
  if (low === ' ' || low === 'spacebar') return 'space';
  return low === 'shift' ? 'shift' : '';
}

export function isMoveKey(key: string): boolean {
  return key in MOVE_KEYS;
}

export function isLookKey(key: string): boolean {
  return key in LOOK_KEYS;
}

export function wayOfKeys(held: string[]): Way {
  return together(held, MOVE_KEYS, MOVE_PAIRS);
}

export function gazeOfKeys(held: string[]): Gaze {
  return together(held, LOOK_KEYS, LOOK_PAIRS);
}

/** The two things every world can be asked for, whatever else it offers. */
export const JUMP = 'Jump';
export const SPRINT = 'Sprint';
/** What the one thing to do is done with: the model's word for setting a hand to something. */
export const ATTACK = 'Attack';

/**
 * A world lists its actions by its own names ("attack", "dash", "crouch"). The kit that
 * sends them knows its four built-in ones by another spelling, each with a key of its own
 * ("Attack" is J, "Sprint" is L), and passes any other word on untouched. So the four are
 * sent in the kit's spelling. Sent as the world spells it, a press reaches the model as a
 * word it does nothing with: that is how the first button for a thing to do did nothing.
 */
const SENT: Record<string, string> = {
  jump: JUMP,
  dash: SPRINT,
  sprint: SPRINT,
  crouch: 'Crouch',
  attack: ATTACK,
};

export function sentAs(verb: string): string {
  return SENT[verb.toLowerCase()] ?? verb;
}

const VERBS: Record<string, string> = {
  dash: 'Dash',
  attack: 'Attack',
  crouch: 'Crouch',
  ride_horse: 'Horse',
  ride_bicycle: 'Bicycle',
  ride_motorcycle: 'Motorcycle',
  enter_exit_car: 'Car',
  open_close_door: 'Door',
  take_cover: 'Take cover',
  car_light: 'Lights',
  car_horn: 'Horn',
};
/** A world's own word for an action is letters and underscores. Anything else is not shown. */
const VERB = /^[A-Za-z][A-Za-z_ ]{1,31}$/;
export const MOST_VERBS = 5;

/**
 * What a button for one of a world's own actions says: "open_close_door" is "Door". The
 * model's word for setting a hand to something is "attack", and nobody is fought in a
 * scene: where a world has its one thing to do, that button reads what the thing is
 * ("Ring the bell").
 */
export function verbLabel(verb: string, aim: Aim | null = null): string {
  if (aim && sentAs(verb) === ATTACK) return aim.label;
  const known = VERBS[verb.toLowerCase()];
  if (known) return known;
  const words = verb.replace(/_/g, ' ').trim().toLowerCase();
  return words ? words[0].toUpperCase() + words.slice(1, 18) : '';
}

/**
 * The actions a world says it has, as buttons: each once, in the world's own order, and
 * without the two that have buttons of their own. A world names its actions itself, and
 * it does nothing with one it did not name, so nothing is offered that it did not.
 */
export function verbsFrom(said: unknown): string[] {
  const found: string[] = [];
  for (const one of Array.isArray(said) ? said : []) {
    if (typeof one !== 'string' || !VERB.test(one)) continue;
    const low = one.toLowerCase();
    if (sentAs(one) === JUMP || sentAs(one) === SPRINT) continue;
    if (!found.some((had) => had.toLowerCase() === low)) found.push(one);
  }
  return found.slice(0, MOST_VERBS);
}

/**
 * A scene's buttons: its world's own actions and, first among them, the one thing to do
 * where the world has one. That button is there whether or not the world listed the
 * action it is done with: the page has told the player there is a thing to do, and the
 * model takes the action in any world.
 */
export function buttonsFor(verbs: string[], aim: Aim | null): string[] {
  if (!aim) return verbs;
  return [ATTACK, ...verbs.filter((verb) => sentAs(verb) !== ATTACK)].slice(0, MOST_VERBS);
}

/**
 * What a scene's buttons did, for the game to write down: what the world listed, in its
 * own spelling; what was pressed, as it was sent, and how often; and what the model would
 * not take. A world's picture goes straight from its maker to the phone, so this is all
 * the game's maker ever learns of a button that did nothing.
 */
export type Did = {
  listed: string[] | null;
  pressed: Record<string, number>;
  refused: Record<string, number>;
  /** A few things the page noticed, each a word from a short list (NOTES, below). */
  notes: Partial<Record<Note, string>>;
};

export const MOST_LISTED = 12;

/**
 * What a page may note of a scene, and nothing else: how its sound stood (one of SOUNDS,
 * below); the seconds of its own picture in which a directed scene showed the act it was
 * told ("12-16", or "?" when it named none); the model's own word for how that sentence
 * stood when the page last heard, in small letters ("executed", "pending": the model's
 * maker does not list them for this kind of scene, so it is carried as it came and read
 * by a person); and what became of the model's own pause, where the moment was to be held
 * by it ("pause": it held; "no": the model would not; "stuck": it paused and would not go
 * on). The game takes these forms and no other.
 */
export const NOTES = ['sound', 'shown', 'mark', 'held'] as const;
export type Note = (typeof NOTES)[number];
const NOTED: Record<Note, RegExp> = {
  sound: /^(none|came|on|off)$/,
  shown: /^(\?|\d{1,3}-\d{1,3})$/,
  mark: /^[a-z_]{1,16}$/,
  held: /^(pause|no|stuck)$/,
};

export function nothingDone(): Did {
  return { listed: null, pressed: {}, refused: {}, notes: {} };
}

/** What a world listed, as it listed it. Anything that is not a word of its own is "?". */
export function listedFrom(said: unknown): string[] {
  return (Array.isArray(said) ? said : [])
    .slice(0, MOST_LISTED)
    .map((one) => (typeof one === 'string' && VERB.test(one) ? one : '?'));
}

const tally = (counted: Record<string, number>, most: number) =>
  Object.entries(counted)
    .slice(0, most)
    .map(([what, times]) => `${what}=${Math.min(times, 999)}`)
    .join(',');

/** The short code a refusal is counted under: the vendor's own, or "unknown". */
export function refusalCode(code: string): string {
  return code.replace(/[^A-Za-z0-9_.:-]/g, '').slice(0, 40) || 'unknown';
}

/**
 * The count as it is sent: "dash,jump,attack|Attack=3,Jump=1|10010001=3". A world that
 * never said what it could do is "~", and one that listed nothing is "-". What the page
 * noted comes last when there is any: "~|||sound=on,shown=12-16". Nothing at all to say is
 * said with nothing.
 */
export function didLine(did: Did): string {
  const pressed = tally(did.pressed, 8);
  const refused = tally(did.refused, 4);
  const noted = NOTES.filter((note) => NOTED[note].test(did.notes[note] ?? ''))
    .map((note) => `${note}=${did.notes[note]}`)
    .join(',');
  if (did.listed === null && !pressed && !refused && !noted) return '';
  const listed = did.listed === null ? '~' : did.listed.join(',') || '-';
  return `${listed}|${pressed}|${refused}${noted ? `|${noted}` : ''}`;
}

/**
 * The model's own word for how the sentence it was last told stands, from the timeline it
 * keeps, in small letters: "executed". Nothing where it gives none, or one that is not a
 * plain word.
 */
export function markFrom(said: unknown): string {
  const told = Array.isArray(said) ? said : [];
  const last = told[told.length - 1] as { status?: unknown } | null | undefined;
  const word = last && typeof last === 'object' && typeof last.status === 'string' ? last.status.toLowerCase() : '';
  return NOTED.mark.test(word) ? word : '';
}

// -- a scene's sound --------------------------------------------------------------------------

/**
 * How a scene's sound stands, as far as its page can know (src/lib/sound.ts): no sound
 * track came; one came, and the page has not been touched since; it is on; or its player
 * turned it off. A browser may keep a page silent until it is touched, and says nothing of
 * it, so a track that came to an untouched page is "came" and no more is claimed.
 */
export const SOUNDS = ['none', 'came', 'on', 'off'] as const;
export type Sound = (typeof SOUNDS)[number];

export function soundNow(has: boolean, wanted: boolean, touched: boolean): Sound {
  if (!has) return 'none';
  if (!wanted) return 'off';
  return touched ? 'on' : 'came';
}

/**
 * What the sound's button says: nothing for a scene with no sound. The three labels were
 * read and approved by the maker on 29 December 2026.
 */
export function soundLabel(sound: Sound): string {
  return { none: '', came: 'Tap for sound', on: 'Sound on', off: 'Sound off' }[sound];
}

/**
 * The seconds of its own picture in which a directed scene showed what it was last told,
 * from the timeline its model keeps: "12-16". "?" for a sentence it took and has named no
 * time for, and nothing when it has been told nothing.
 */
export function shownFrom(said: unknown): string {
  const told = Array.isArray(said) ? said : [];
  const last = told[told.length - 1] as { start_time?: unknown; end_time?: unknown } | undefined;
  if (!last || typeof last !== 'object') return '';
  const { start_time: from, end_time: to } = last;
  const whole = (value: unknown) =>
    typeof value === 'number' && Number.isFinite(value) && value >= 0 && value < 1000;
  return whole(from) && whole(to) ? `${Math.round(from as number)}-${Math.round(to as number)}` : '?';
}
