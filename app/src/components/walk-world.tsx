/**
 * A place being stepped into, built once at the model's maker. There are two kinds.
 *
 * A *world* is the last place of a finished story, walked, looked about and acted in for a
 * minute. A *directed* scene is a moment that waits: it shows the acts its player may
 * choose between, and a tap shows the scene doing the one that was tapped. The game is
 * told of the tap first, and it is the game's answer that the scene is then told. Nothing
 * is steered there, and no clock is shown: the moment waits as long as the game lets it.
 *
 * The page it is on has already traded its pass (src/app/walk.tsx). Here it waits its
 * turn if every place is taken, joins the scene the game has started, waits the half
 * minute its world takes to build, and then steers: one thumb walks, the other looks, and
 * the world says which actions it has. Everything that matters is still the game's to
 * decide: when the scene begins to count, when it ends, and whether anything is taken for
 * it. The page shows the picture, steers it, and says that it is still here.
 *
 * Nothing seen here changes the story: where a tap matters to one, it is the tap the game
 * was told of that does, and never the picture.
 */

import { createElement, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Body, Busy, Button, Muted, Title } from '@/components/ui';
import { Hold, Stick } from '@/components/walk-pads';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import { type Api, ApiError } from '@/lib/api';
import { CAN_TRAVEL, travel, type Traveller } from '@/lib/oyster';
import { API_URL } from '@/lib/session';
import {
  aimFrom,
  asSentence,
  buttonsFor,
  CAN,
  clock,
  codeOf,
  type Did,
  didLine,
  type Frame,
  type Gaze,
  gazeFrom,
  gazeOfKeys,
  isLookKey,
  isDirected,
  isMoveKey,
  isPicture,
  JUMP,
  keepFrame,
  keyOf,
  listedFrom,
  nothingDone,
  type OpenedBuilt,
  sentAs,
  markFrom,
  shownFrom,
  type Sound,
  soundLabel,
  soundNow,
  SPRINT,
  type Step,
  STEPS,
  stoppedAt,
  tapFrom,
  verbLabel,
  verbsFrom,
  type Way,
  wayFrom,
  wayOfKeys,
  whyAfter,
  wordCounts,
} from '@/lib/walk';

type Phase = 'waiting' | 'connecting' | 'building' | 'opening' | 'live' | 'over' | 'stopped';

/** The browser's video element, as far as this page uses it. */
type Picture = { srcObject: unknown; videoWidth?: number; videoHeight?: number };

/** How often the page does things, in milliseconds. A test gives shorter ones. */
export type WorldTiming = { beat: number; tick: number; settle: number; keep: number; rest: number };

const TIMING: WorldTiming = {
  beat: 5000, // how often the page says it is still here
  tick: 500, // how often the clock on the screen is brought up to date
  settle: 1500, // how long a moment's opening shot is on the screen before its pause is asked for
  keep: 150, // how often the picture is kept while a pause is on its way
  // How long a pause that has held is left alone before the scene is asked to go on. The
  // model's maker has its own phone kits wait this long: its servers are still putting a
  // paused scene away. The kit for the web does not wait, so the page does.
  rest: 3000,
};
const MOST_WAITS = 150; // about ten minutes in the line

const DID_NOT_START = 'The scene did not start. Nothing was taken for it.';
/** With this many seconds of its wait left, a directed scene says its moment is passing. */
const PASSING = 10;

/**
 * What a directed scene says when it is over: what was chosen, and where a story goes on
 * from it. ``told`` is the game's own word, when it would not take the tap.
 */
function afterwards(chose: string, story: boolean, told: string, stay = false): string {
  // While a clip of the act is on its way the page asks, in its next line, to be kept open
  // a moment. It does not say in the same breath that it can be closed.
  const close = stay ? '' : ' You can close this page.';
  if (told) return `${told}${close}`;
  if (chose) return `You chose: ${chose}.${story ? ' The story goes on in the game.' : ''}${close}`;
  const still = story ? ' It is still yours to answer, in the game.' : '';
  return `The moment went by, and nothing was chosen.${still}${close}`;
}
const NO_ACTS = 'This scene cannot be played on this page. Nothing was started, and nothing was taken for it.';
/**
 * What is said of the clip of an act, while the game is being handed it and once it has
 * sent it on. Both lines were read and approved by the maker on 29 December 2026.
 */
const CLIP_WORDS = {
  sending: 'A clip of it is on its way to your chat. Keep this page open a moment.',
  sent: 'A clip of it is in your chat.',
};
const NOT_HERE = 'This page opens from the game. Tap “Step inside” there, and it brings you back here.';

export type WalkWorldProps = {
  opened: OpenedBuilt;
  api: Api;
  wait: (ms: number) => Promise<void>;
  timing?: Partial<WorldTiming>;
  /** Whether a test stands in for the browser: then a scene may be shown with no picture. */
  tested?: boolean;
  /** Where the page was opened, if inside another app's browser: the game is told. */
  inside?: '' | 'telegram' | 'app';
};

type Web = {
  navigator?: { sendBeacon?: (url: string, body: string) => boolean };
  addEventListener?: (name: string, handler: (event: never) => void) => void;
  removeEventListener?: (name: string, handler: (event: never) => void) => void;
};

const web = globalThis as unknown as Web;

export default function WalkWorld({ opened, api, wait, tested, inside = '', ...props }: WalkWorldProps) {
  const timing = useMemo(() => ({ ...TIMING, ...props.timing }), [props.timing]);
  const [phase, setPhase] = useState<Phase>('connecting');
  const [words, setWords] = useState('');
  const [ahead, setAhead] = useState(0);
  const [left, setLeft] = useState(0);
  const [again, setAgain] = useState(false);
  const [where, setWhere] = useState('');
  const [round, setRound] = useState(0);
  const [verbs, setVerbs] = useState<string[]>([]);
  // The one thing to do there, if this world has such a thing.
  const aim = useMemo(() => (isDirected(opened) ? null : aimFrom(opened.aim)), [opened]);
  // A directed scene: what it puts to its player, the act that stands once one is tapped,
  // and whether the scene took the sentence for it.
  const directed = isDirected(opened);
  const tap = useMemo(() => (isDirected(opened) ? tapFrom(opened.tap) : null), [opened]);
  const [chosen, setChosen] = useState<number | null>(null);
  const [shown, setShown] = useState<'' | 'yes' | 'no'>('');
  // What the game said when it would not take a tap: the story was answered elsewhere.
  const [told, setTold] = useState('');
  const choice = useRef<number | null>(null);
  // The scene's sound, as far as the page can know of it (src/lib/sound.ts): whether a
  // sound track came, whether its player wants it, and whether the page has been touched
  // since it came. A scene with no sound has no button for it.
  const [sound, setSound] = useState<Sound>('none');
  const wantsSound = useRef(true);
  const touchedAt = useRef(0); // which sound track the last tap came after: 0 for none
  // A moment held by the model's own pause (``tap.pause``): the pause being asked for,
  // until it is answered; whether the model is paused; and the picture kept meanwhile.
  // From the asking until the scene goes on, the picture is kept a frame at a time, and
  // whenever the scene sends none (a paused one does not) the last frame kept is shown.
  const pausing = useRef<Promise<void> | null>(null);
  const paused = useRef(false);
  const heldAt = useRef(0); // when the pause held
  const keeping = useRef<ReturnType<typeof setInterval> | null>(null);
  const [still, setStill] = useState(false);
  const frame = useRef<Frame | null>(null);
  // A clip of the act (``tap.clip``): recorded in this browser from when the act is
  // shown, and handed to the game as the scene ends, which sends it to the player's chat.
  const [clip, setClip] = useState<'' | 'sending' | 'sent'>('');
  /** The scene shows its own picture again: nothing more is kept. */
  const letGo = useCallback(() => {
    if (keeping.current) clearInterval(keeping.current);
    keeping.current = null;
    setStill(false);
  }, []);
  // A phone on its side has room between its two sticks for the world's own actions, and
  // shows the picture nearly twice as large. Upright, they go above the sticks.
  const screen = useWindowDimensions();
  const wide = screen.width > screen.height && screen.width >= 560;

  const traveller = useRef<Traveller | null>(null);
  const video = useRef<Picture | null>(null);
  const phaseNow = useRef<Phase>('connecting');
  const endsAt = useRef(0);
  // How far this try has got, and the vendor's own code for whatever last stood in the way.
  const stepNow = useRef<Step | ''>('');
  const whyNow = useRef('');
  // The vendor's name for the place this try built or opened: handed on to the game.
  const placeNow = useRef('');
  // What this try's buttons did: what the world listed, what was pressed, what was refused.
  const did = useRef<Did>(nothingDone());
  // What each thumb, and the keyboard, is asking for. A thumb on a stick comes first.
  const thumbs = useRef<{ way: Way; gaze: Gaze }>({ way: 'None', gaze: 'None' });
  const keys = useRef<{ move: string[]; look: string[] }>({ move: [], look: [] });
  const sent = useRef('None/None');

  const go = useCallback((next: Phase) => {
    phaseNow.current = next;
    setPhase(next);
  }, []);

  /**
   * The scene is not going to play on this try. ``placed`` is for a scene that was begun
   * and did not start: the page then also says how far it had got, which is what whoever
   * looks into it needs to hear.
   */
  const stop = useCallback(
    (why: string, mayTryAgain = false, placed = false) => {
      setWords(why);
      setAgain(mayTryAgain);
      setWhere(placed ? stoppedAt(stepNow.current, whyNow.current) : '');
      go('stopped');
    },
    [go],
  );

  /** This try has got as far as ``step``. */
  const reach = useCallback((step: Step) => {
    if (STEPS.indexOf(step) > (stepNow.current ? STEPS.indexOf(stepNow.current) : -1)) stepNow.current = step;
  }, []);

  /** The scene is over for this page: let go of the picture, and tell the game. */
  const leave = useCallback(
    async (toPhase: Phase = 'over') => {
      const travelling = traveller.current;
      traveller.current = null;
      if (phaseNow.current !== 'stopped') go(toPhase);
      // What was recorded of the act is taken before the picture is let go of.
      const taken = travelling ? await travelling.recorded() : null;
      if (travelling) await travelling.leave();
      await api
        .walkLeave(opened.token, stepNow.current, whyNow.current, didLine(did.current), placeNow.current)
        .catch(() => undefined);
      if (taken) {
        // The scene is over at the game by now: the clip is handed over, and sent on.
        setClip('sending');
        setClip((await api.walkClip(opened.token, taken)) ? 'sent' : '');
      }
    },
    [api, go, opened.token],
  );

  /** How the scene's sound stands now: on the screen, and in what the game is told. */
  const tune = useCallback(() => {
    const travelling = traveller.current;
    if (!travelling) return;
    const touched = touchedAt.current === travelling.soundNth();
    const now = soundNow(travelling.hasSound(), wantsSound.current, touched);
    did.current.notes.sound = now;
    setSound(now);
  }, []);

  const becameLive = useCallback(() => {
    if (phaseNow.current !== 'opening' || !traveller.current) return;
    reach('picture');
    endsAt.current = Date.now() + opened.seconds * 1000;
    setLeft(opened.seconds);
    go('live');
    void api
      .walkBeat(opened.token, true, stepNow.current, whyNow.current)
      .then((beat) => {
        if (beat.status === 'live') endsAt.current = Date.now() + beat.left * 1000;
      })
      .catch(() => undefined);
  }, [api, go, opened.seconds, opened.token, reach]);

  /**
   * One of a directed scene's acts was tapped. The game is told first, and the act it
   * answers with is the one that stands: only then is the scene told, in that act's own
   * sentence. The scene is then left as long as the game says the act has to play.
   */
  const choose = useCallback(
    async (index: number) => {
      if (!tap || choice.current !== null) return;
      choice.current = index;
      setChosen(index);
      try {
        const answer = await api.walkAct(opened.token, index);
        choice.current = answer.deed;
        setChosen(answer.deed);
        endsAt.current = Date.now() + answer.left * 1000;
        // A moment held by the model's pause goes on first, and is told its sentence once
        // it is running. The model's maker has its phone kits keep a sentence given during
        // a pause until the scene runs again; its kit for the web sends one at once, and
        // does not say whether the model took it. So the page keeps it. A pause still on
        // its way is let finish, and one that has only just held is given its rest.
        await pausing.current;
        let stuck = '';
        if (paused.current) {
          const rest = heldAt.current + timing.rest - Date.now();
          if (rest > 0) await new Promise((resolve) => setTimeout(resolve, rest));
          stuck = (await traveller.current?.resume()) ?? '';
          paused.current = false;
          if (stuck) {
            // It will not go on: the act cannot be shown, and its last picture stays.
            did.current.notes.held = 'stuck';
            did.current.refused[stuck] = (did.current.refused[stuck] ?? 0) + 1;
          } else letGo();
        }
        const took = stuck ? false : await traveller.current?.direct(tap.deeds[answer.deed].does);
        const showing = took !== false;
        setShown(showing ? 'yes' : 'no');
        // The act is being shown from here: where a clip of it is kept, it is recorded.
        if (showing && tap.clip) traveller.current?.record();
      } catch (error) {
        // The game did not take it, so nothing was chosen. A scene that is over says so,
        // and so does a story that was answered where it is told, a moment before: the
        // game's own words for that are shown. Any other trouble puts the acts back to be
        // tapped again.
        choice.current = null;
        setChosen(null);
        if (error instanceof ApiError && (error.status === 410 || error.status === 409)) {
          if (error.status === 409) setTold(asSentence(error.message, ''));
          void leave();
        }
      }
    },
    [api, leave, letGo, opened.token, tap, timing],
  );

  // -- waiting for a place, joining the scene, its world being built ------------------------------

  useEffect(() => {
    let here = true;
    (async () => {
      if (!CAN_TRAVEL && !tested) {
        stop('A scene opens in your browser, from the link the game gives you.');
        return;
      }
      if (directed && !tap) {
        // Said before anything is asked for: a scene with nothing to tap is not begun.
        stop(NO_ACTS);
        return;
      }
      try {
        for (let tries = 0; here && tries < MOST_WAITS; tries += 1) {
          const answer = await api.walkEnter(opened.token, CAN, inside);
          if (!here) {
            // The page went while it was asking. A scene begun for it is handed straight
            // back: left to be found quiet, it would be held at the vendor meanwhile, at the
            // game's cost, and counted as a start of this player's that came to nothing.
            if (answer.status === 'go') void api.walkLeave(opened.token).catch(() => undefined);
            return;
          }
          if (answer.status === 'wait') {
            setAhead(answer.ahead);
            go('waiting');
            await wait(Math.max(1, answer.again_in) * 1000);
            continue;
          }
          go('connecting');
          // A new try: nothing is known of it yet.
          stepNow.current = 'join';
          whyNow.current = '';
          placeNow.current = '';
          did.current = nothingDone();
          setVerbs([]);
          endsAt.current = Date.now() + answer.left * 1000;
          const travelling = await travel({
            go: { jwt: answer.jwt, session: answer.session, standin: answer.standin === true },
            words: opened.scene,
            video: video.current,
            still: () => api.walkStill(opened.token),
            watch: {
              onStep: (step) => {
                reach(step);
                if (!here || phaseNow.current === 'stopped' || phaseNow.current === 'over') return;
                go(step === 'built' || step === 'started' ? 'opening' : 'building');
              },
              onTrouble: (code) => {
                whyNow.current = whyAfter(whyNow.current, code);
              },
              onVerbs: (said) => {
                did.current.listed = listedFrom(said);
                setVerbs(verbsFrom(said));
              },
              onRefused: (code) => {
                did.current.refused[code] = (did.current.refused[code] ?? 0) + 1;
              },
              onPlace: (name) => {
                placeNow.current = name;
              },
              onTold: (timeline) => {
                // When the scene shows the act it was told: its own word, kept for the maker.
                const shown = choice.current === null ? '' : shownFrom(timeline);
                if (shown) did.current.notes.shown = shown;
                // And how the model itself says that sentence stands, as it last said.
                const mark = shown ? markFrom(timeline) : '';
                if (mark) did.current.notes.mark = mark;
              },
              onOver: () => {
                if (!here) return;
                if (phaseNow.current === 'live') void leave();
                else if (phaseNow.current !== 'stopped' && phaseNow.current !== 'over') {
                  void leave('stopped');
                  stop(DID_NOT_START, true, true);
                }
              },
            },
          });
          if (!here) {
            await travelling.leave();
            void api.walkLeave(opened.token).catch(() => undefined);
            return;
          }
          traveller.current = travelling;
          if (phaseNow.current !== 'stopped' && phaseNow.current !== 'over') go('opening');
          // In a browser the picture itself is waited for: a scene has begun when the page
          // holds one of real size. Where a test stands in for the browser there is none.
          if (wordCounts(Platform.OS, video.current)) becameLive();
          return;
        }
        if (here) stop('The line did not move. Nothing was taken: open the scene again from the game.');
      } catch (error) {
        if (!here) return;
        const refused = error instanceof ApiError;
        if (!refused) whyNow.current = whyAfter(whyNow.current, codeOf(error));
        await api
          .walkLeave(opened.token, stepNow.current, whyNow.current, '', placeNow.current)
          .catch(() => undefined);
        // The game's own word is final. Trouble on the way to the picture may be tried again.
        stop(refused ? asSentence(error.message, NOT_HERE) : DID_NOT_START, !refused, !refused);
      }
    })();
    return () => {
      here = false;
    };
  }, [api, becameLive, directed, go, inside, leave, opened, reach, round, stop, tap, tested, wait]);

  // -- still here, and how long is left -----------------------------------------------------------

  useEffect(() => {
    if (phase === 'waiting' || phase === 'over' || phase === 'stopped') return undefined;
    const beats = setInterval(() => {
      void api
        .walkBeat(
          opened.token,
          phaseNow.current === 'live',
          stepNow.current,
          whyNow.current,
          didLine(did.current),
          placeNow.current,
        )
        .then((beat) => {
          // The game's own word on why it is over (its story was answered where it is
          // told) is what the page then says. Left to itself the page said that nothing
          // had been chosen, and that the moment was still the player's to answer.
          if (typeof beat.said === 'string' && beat.said) setTold(asSentence(beat.said, ''));
          if (beat.status === 'live') {
            if (phaseNow.current === 'live') endsAt.current = Date.now() + beat.left * 1000;
          } else if (phaseNow.current === 'live') void leave();
          else if (beat.status === 'ready') {
            // The game ended a scene that never began: nothing was taken for it.
            const travelling = traveller.current;
            traveller.current = null;
            void travelling?.leave();
            stop(DID_NOT_START, true, true);
          } else void leave();
        })
        .catch(() => undefined);
    }, timing.beat);
    const ticks = setInterval(() => {
      if (phaseNow.current !== 'live') return;
      tune(); // a sound track may arrive a moment after the picture, or end before it
      const seconds = Math.max(0, Math.ceil((endsAt.current - Date.now()) / 1000));
      setLeft(seconds);
      if (seconds === 0) void leave();
    }, timing.tick);
    return () => {
      clearInterval(beats);
      clearInterval(ticks);
    };
  }, [api, leave, opened.token, phase, stop, timing, tune]);

  // -- a tap anywhere lets a browser play a scene's sound ---------------------------------------------

  useEffect(() => {
    if (phase !== 'live') return undefined;
    // Heard as the vendor's code hears it, which starts the sound at a click or a touch.
    // A tap before any sound came proves nothing: the browser is asked when the sound is.
    const tapped = () => {
      if (!traveller.current?.hasSound()) return;
      touchedAt.current = traveller.current.soundNth();
      tune();
    };
    for (const name of ['click', 'touchstart']) web.addEventListener?.(name, tapped);
    return () => {
      for (const name of ['click', 'touchstart']) web.removeEventListener?.(name, tapped);
    };
  }, [phase, tune]);

  // -- a moment held by the model's own pause ---------------------------------------------------------

  useEffect(() => {
    if (phase !== 'live' || !tap?.pause) return undefined;
    // The opening shot is given a moment on the screen first. A tap that comes before
    // the pause is asked for needs none: the scene simply goes on.
    setTimeout(() => {
      const travelling = traveller.current;
      if (!travelling || choice.current !== null) return;
      keeping.current = setInterval(() => setStill(!keepFrame(video.current, frame.current)), timing.keep);
      pausing.current = travelling.pause().then((refused) => {
        pausing.current = null;
        paused.current = !refused;
        heldAt.current = Date.now();
        did.current.notes.held = refused ? 'no' : 'pause';
        if (refused) letGo(); // nothing was paused: the picture never stopped
      });
    }, timing.settle);
    // A page that is left has no scene to ask anything of, and keeps nothing more.
    return letGo;
  }, [letGo, phase, tap, timing]);

  // -- a page that is closed takes its scene with it ------------------------------------------------

  useEffect(() => {
    const bye = () => {
      if (phaseNow.current !== 'over' && phaseNow.current !== 'stopped') {
        const at = stepNow.current ? { at: stepNow.current } : {};
        const why = stepNow.current && whyNow.current ? { why: whyNow.current } : {};
        const told = didLine(did.current);
        const place = placeNow.current;
        web.navigator?.sendBeacon?.(
          `${API_URL}/v1/walk/leave`,
          JSON.stringify({ token: opened.token, ...at, ...why, ...(told ? { did: told } : {}), place }),
        );
      }
    };
    web.addEventListener?.('pagehide', bye);
    return () => {
      web.removeEventListener?.('pagehide', bye);
      bye();
      void traveller.current?.leave();
    };
  }, [opened.token]);

  // -- steering ---------------------------------------------------------------------------------

  /** Tell the world what is wanted now, if that has changed: a thumb first, then the keys. */
  const steer = useCallback(() => {
    if (phaseNow.current !== 'live') return;
    const way = thumbs.current.way !== 'None' ? thumbs.current.way : wayOfKeys(keys.current.move);
    const gaze = thumbs.current.gaze !== 'None' ? thumbs.current.gaze : gazeOfKeys(keys.current.look);
    const asked = `${way}/${gaze}`;
    if (asked === sent.current) return;
    sent.current = asked;
    traveller.current?.steer(way, gaze);
  }, []);

  const walk = useCallback(
    (dx: number, dy: number) => {
      thumbs.current = { ...thumbs.current, way: wayFrom(dx, dy) };
      steer();
    },
    [steer],
  );
  const look = useCallback(
    (dx: number, dy: number) => {
      thumbs.current = { ...thumbs.current, gaze: gazeFrom(dx, dy) };
      steer();
    },
    [steer],
  );
  /** One more press of an action: counted, and given back in the spelling it is sent in. */
  const sending = useCallback((action: string) => {
    const sent = sentAs(action);
    did.current.pressed[sent] = (did.current.pressed[sent] ?? 0) + 1;
    return sent;
  }, []);
  const hold = useCallback(
    (action: string) => {
      if (phaseNow.current === 'live') traveller.current?.hold(action ? sending(action) : '');
    },
    [sending],
  );
  const act = useCallback(
    (verb: string) => {
      if (phaseNow.current === 'live') traveller.current?.act(sending(verb));
    },
    [sending],
  );

  useEffect(() => {
    // A directed scene is told what happens by its buttons and by nothing else: it has no
    // keys to walk by, and nothing to let go of when the page is not looked at. (Its page
    // listened all the same, and sent a world's commands to a model that has none.)
    if (phase !== 'live' || directed) return undefined;
    sent.current = 'None/None';
    const down = (event: { key: string; repeat?: boolean; preventDefault: () => void }) => {
      const key = keyOf(event.key);
      if (!key) return;
      event.preventDefault();
      if (event.repeat) return;
      if (key === 'space') hold(JUMP);
      else if (key === 'shift') hold(SPRINT);
      else {
        const held = isMoveKey(key) ? keys.current.move : keys.current.look;
        if (!held.includes(key)) held.push(key);
        steer();
      }
    };
    const up = (event: { key: string }) => {
      const key = keyOf(event.key);
      if (!key) return;
      if (key === 'space' || key === 'shift') hold('');
      else {
        if (isMoveKey(key)) keys.current.move = keys.current.move.filter((one) => one !== key);
        if (isLookKey(key)) keys.current.look = keys.current.look.filter((one) => one !== key);
        steer();
      }
    };
    // A key let go while the page is not looked at is never heard of again: everything is
    // let go, so that nothing keeps steering by itself.
    const blur = () => {
      keys.current = { move: [], look: [] };
      thumbs.current = { way: 'None', gaze: 'None' };
      sent.current = 'None/None';
      traveller.current?.rest();
    };
    web.addEventListener?.('keydown', down as (event: never) => void);
    web.addEventListener?.('keyup', up as (event: never) => void);
    web.addEventListener?.('blur', blur as (event: never) => void);
    return () => {
      web.removeEventListener?.('keydown', down as (event: never) => void);
      web.removeEventListener?.('keyup', up as (event: never) => void);
      web.removeEventListener?.('blur', blur as (event: never) => void);
    };
  }, [directed, hold, phase, steer]);

  // -- what is on the screen ----------------------------------------------------------------------

  // One function for as long as the page lives. A new one at every redraw would be handed
  // the element again each time.
  const hang = useCallback((found: Picture | null) => {
    video.current = found;
  }, []);

  const picture =
    Platform.OS === 'web'
      ? createElement('video', {
          ref: hang,
          autoPlay: true,
          playsInline: true,
          muted: true,
          // "Playing" alone is not the scene: a failed connection plays a black speck. The
          // picture has begun when it has the size of one, which may be a moment later.
          onPlaying: () => isPicture(video.current) && becameLive(),
          onResize: () => isPicture(video.current) && becameLive(),
          style: { position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain' },
        })
      : null;

  // The frame kept for a paused scene, over the picture and of its shape: shown only
  // while the scene sends none.
  const keep = useCallback((found: Frame | null) => {
    frame.current = found;
  }, []);
  const kept =
    Platform.OS === 'web'
      ? createElement('canvas', {
          ref: keep,
          'data-testid': 'walk-still',
          style: {
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: 'contain',
            display: still ? 'block' : 'none',
          },
        })
      : null;

  // The world's own actions, a button each, and the one thing to do before them.
  const buttons = buttonsFor(verbs, aim);
  const actions = buttons.length ? (
    <View style={wide ? styles.between : styles.verbs} pointerEvents="box-none">
      {buttons.map((verb) => (
        <Hold
          key={verb}
          id={`walk-verb-${verb}`}
          label={verbLabel(verb, aim)}
          onDown={() => act(verb)}
          onUp={() => undefined}
        />
      ))}
    </View>
  ) : null;

  // The scene's sound, for a scene that has any: the button says how it stands, and a tap
  // changes it. On a page nobody has touched, the tap itself is what the browser waits for.
  // It is shown on a directed scene: the world that was walked in had no sound.
  const sounds =
    sound === 'none' ? null : (
      <Pressable
        testID="walk-sound"
        accessibilityRole="button"
        accessibilityLabel={sound === 'on' ? 'Turn the sound off' : 'Turn the sound on'}
        onPress={() => {
          wantsSound.current = sound !== 'on';
          touchedAt.current = traveller.current?.soundNth() ?? 0;
          traveller.current?.sound(wantsSound.current);
          tune();
        }}>
        <Text style={styles.pill}>{soundLabel(sound)}</Text>
      </Pressable>
    );

  // A directed scene's own face: what it asks, its acts to tap, and then the act that
  // stands. There are no sticks and no clock.
  const deed = tap && chosen !== null ? tap.deeds[chosen] : null;
  const moment = tap ? (
    <View style={styles.hud} pointerEvents="box-none">
      <View pointerEvents="box-none">
        <View style={[styles.top, styles.topEnd]} pointerEvents="box-none">
          {sounds}
          <Pressable testID="walk-leave" accessibilityRole="button" onPress={() => void leave()}>
            <Text style={styles.pill}>Leave</Text>
          </Pressable>
        </View>
        {wide || Platform.OS !== 'web' ? null : (
          <Text testID="walk-turn" style={styles.hint}>
            Turn your phone on its side for a bigger picture.
          </Text>
        )}
      </View>
      <View style={styles.deeds} pointerEvents="box-none">
        {deed ? (
          <Text testID="walk-chosen" style={styles.aim}>
            {shown === 'no' ? `${deed.label}. The scene could not show it.` : deed.label}
          </Text>
        ) : (
          <>
            {tap.asks ? (
              <Text testID="walk-asks" style={styles.aim}>
                {tap.asks}
              </Text>
            ) : null}
            {left <= PASSING ? (
              <Text testID="walk-passing" style={styles.hint}>
                {tap.story ? 'The moment is passing. Choose now, or answer in the game.' : 'The moment is passing.'}
              </Text>
            ) : null}
            <View style={wide ? styles.deedsWide : styles.deedsTall} pointerEvents="box-none">
              {tap.deeds.map((one, index) => (
                <Pressable
                  key={one.label}
                  testID={`walk-deed-${index}`}
                  accessibilityRole="button"
                  accessibilityLabel={one.label}
                  onPress={() => void choose(index)}
                  style={({ pressed }) => [styles.deed, pressed && styles.deedDown]}>
                  <Text style={styles.deedWords}>{one.label}</Text>
                </Pressable>
              ))}
            </View>
          </>
        )}
      </View>
    </View>
  ) : null;

  return (
    <View style={styles.stage}>
      {picture}
      {kept}
      {phase === 'live' && moment ? moment : null}
      {phase === 'live' && !moment ? (
        <View style={styles.hud} pointerEvents="box-none">
          <View pointerEvents="box-none">
            <View style={styles.top} pointerEvents="box-none">
              <Text testID="walk-left" style={[styles.pill, left <= 10 && styles.pillLow]}>
                {clock(left)}
              </Text>
              <Pressable testID="walk-leave" accessibilityRole="button" onPress={() => void leave()}>
                <Text style={styles.pill}>Leave</Text>
              </Pressable>
            </View>
            {aim ? (
              <Text testID="walk-aim" style={styles.aim}>
                {aim.line}
              </Text>
            ) : null}
            {wide || Platform.OS !== 'web' ? null : (
              <Text testID="walk-turn" style={styles.hint}>
                Turn your phone on its side for a bigger picture.
              </Text>
            )}
          </View>
          <View style={styles.bottom} pointerEvents="box-none">
            {wide ? null : actions}
            <View style={styles.pads} pointerEvents="box-none">
              <View style={styles.pad}>
                <Stick id="walk-stick" label="Walk" onMove={walk} />
                <Text style={styles.under}>Walk</Text>
              </View>
              {wide ? actions : null}
              <View style={styles.pad}>
                <View style={styles.holds}>
                  <Hold id="walk-jump" label="Jump" onDown={() => hold(JUMP)} onUp={() => hold('')} />
                  <Hold id="walk-sprint" label="Sprint" onDown={() => hold(SPRINT)} onUp={() => hold('')} />
                </View>
                <Stick id="look-stick" label="Look" onMove={look} />
                <Text style={styles.under}>Look</Text>
              </View>
            </View>
          </View>
        </View>
      ) : null}
      {phase !== 'live' ? (
        <View style={styles.curtain}>
          <View style={styles.words}>
            {opened.title ? <Muted>{opened.title}</Muted> : null}
            {phase === 'waiting' ? (
              <>
                <Title>{ahead > 0 ? `${ahead} ahead of you` : 'You are next'}</Title>
                <Body testID="walk-status">
                  Every place is taken just now. Your scene starts as soon as one is free. Nothing is taken
                  for it while you wait.
                </Body>
              </>
            ) : null}
            {phase === 'connecting' ? <Busy label="Finding the place" /> : null}
            {phase === 'building' ? (
              <>
                <Busy label={directed ? 'Setting the scene' : 'Building your world'} />
                <Body testID="walk-status">
                  {directed
                    ? 'The moment is being made for you. This takes about half a minute.'
                    : 'It is made for you, from your story’s last place. This takes about half a minute.'}
                </Body>
                {aim ? <Muted testID="walk-aim-soon">When it opens: {aim.line}</Muted> : null}
                {tap?.asks ? <Muted testID="walk-asks-soon">When it opens: {tap.asks}</Muted> : null}
              </>
            ) : null}
            {phase === 'opening' ? (
              <>
                <Busy label="Opening it" />
                <Body testID="walk-status">
                  {directed ? 'The scene is set. Its picture is on the way.' : 'Your world is built. Its picture is on the way.'}
                </Body>
                {aim ? <Muted testID="walk-aim-soon">When it opens: {aim.line}</Muted> : null}
                {tap?.asks ? <Muted testID="walk-asks-soon">When it opens: {tap.asks}</Muted> : null}
              </>
            ) : null}
            {phase === 'over' && directed ? (
              <>
                <Title>You are back</Title>
                <Body testID="walk-status">
                  {afterwards(deed?.label ?? '', tap?.story === true, told, clip === 'sending')}
                </Body>
                {clip ? <Muted testID="walk-clip">{CLIP_WORDS[clip]}</Muted> : null}
              </>
            ) : null}
            {phase === 'over' && !directed ? (
              <>
                <Title>You are back</Title>
                <Body testID="walk-status">
                  Nothing you saw there changes the story. That is as you left it, in the game. You can
                  close this page.
                </Body>
              </>
            ) : null}
            {phase === 'stopped' ? (
              <>
                <Title>The scene is not open</Title>
                <Body testID="walk-status">{words}</Body>
                {where ? <Muted testID="walk-where">{where}</Muted> : null}
                {again ? (
                  <Button
                    kind="accent"
                    testID="walk-again"
                    label="Try again"
                    onPress={() => {
                      setAgain(false);
                      go('connecting');
                      setRound((n) => n + 1);
                    }}
                  />
                ) : null}
              </>
            ) : null}
          </View>
        </View>
      ) : null}
    </View>
  );
}

const FILL = { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 } as const;

const styles = StyleSheet.create({
  stage: { flex: 1, backgroundColor: '#000' },
  hud: { ...FILL, justifyContent: 'space-between', padding: Spacing.three },
  top: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  topEnd: { justifyContent: 'flex-end', gap: Spacing.two },
  // A directed scene's acts: stacked under the picture's middle on an upright phone, and
  // side by side along the bottom of one on its side. Each is large enough for a thumb.
  deeds: { gap: Spacing.three, alignItems: 'center' },
  deedsTall: { alignSelf: 'stretch', gap: Spacing.two },
  deedsWide: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.three, justifyContent: 'center' },
  deed: {
    minHeight: 56,
    minWidth: 160,
    paddingVertical: Spacing.three,
    paddingHorizontal: Spacing.four,
    borderRadius: 16,
    backgroundColor: 'rgba(18,20,27,0.82)',
    borderWidth: 1,
    borderColor: Colors.accent,
    alignItems: 'center',
    justifyContent: 'center',
  },
  deedDown: { backgroundColor: 'rgba(18,20,27,0.96)' },
  deedWords: { color: Colors.text, fontFamily: Fonts.sansBold, fontSize: 18, textAlign: 'center' },
  pill: {
    color: Colors.text,
    backgroundColor: 'rgba(18,20,27,0.72)',
    paddingVertical: Spacing.two,
    paddingHorizontal: Spacing.three,
    borderRadius: 999,
    fontSize: 16,
    fontFamily: Fonts.sansBold,
    overflow: 'hidden',
  },
  pillLow: { color: Colors.accent },
  bottom: { gap: Spacing.three },
  hint: { color: Colors.text, opacity: 0.55, fontFamily: Fonts.sans, fontSize: 13, textAlign: 'center', marginTop: Spacing.three },
  verbs: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two, justifyContent: 'center' },
  aim: {
    alignSelf: 'center',
    marginTop: Spacing.two,
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.one,
    borderRadius: 12,
    overflow: 'hidden',
    backgroundColor: 'rgba(0,0,0,0.55)',
    color: Colors.text,
    fontFamily: Fonts.sans,
    fontSize: 15,
    textAlign: 'center',
  },
  // On its side: between the two sticks, along the bottom, level with them.
  between: {
    flex: 1,
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.two,
    justifyContent: 'center',
    alignItems: 'flex-end',
    paddingHorizontal: Spacing.three,
    paddingBottom: 22,
  },
  pads: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end' },
  pad: { gap: Spacing.two, alignItems: 'center' },
  holds: { flexDirection: 'row', gap: Spacing.two },
  under: { color: Colors.text, opacity: 0.6, fontFamily: Fonts.sans, fontSize: 12 },
  curtain: {
    ...FILL,
    backgroundColor: 'rgba(18,20,27,0.94)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: Spacing.four,
  },
  words: { maxWidth: 520, gap: Spacing.three },
});
