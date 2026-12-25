/**
 * A scene being stepped into: the last place of a finished story, to walk around in for a
 * minute.
 *
 * This page is nobody's session. It is opened by a pass in its address, which works once.
 * It trades the pass for a token of its own, waits its turn if every place is taken, and
 * then joins a scene the game itself has started. Everything that matters is the game's to
 * decide: when the scene begins to count, when it ends, and whether anything is taken for
 * it. The page only shows the picture, steers it, and says that it is still here.
 *
 * Before the pass is traded, and so before anything is started, the page looks at where it
 * was opened. Inside another app's browser (a link tapped in a chat) it stops and offers
 * the way to the phone's own browser, because a scene that is started and shows no
 * picture costs the game as much as one that plays (src/lib/door.ts).
 *
 * There are two kinds of scene, and the game says which this is when the pass is traded.
 * A world, built once and then travelled, is shown by its own screen
 * (src/components/walk-world.tsx). The rest of this file shows the first kind: a picture
 * kept moving by its words.
 *
 * Nothing seen here changes the story.
 */

import { createElement, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';

import { Body, Busy, Button, Muted, Title } from '@/components/ui';
import WalkWorld from '@/components/walk-world';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import { Api, ApiError } from '@/lib/api';
import { asksFirst, browserName, doorWords, insideOf, type Place, placeOf, sceneLink, type Seen, wayOut } from '@/lib/door';
import { CAN_PROJECT, project, type Projector } from '@/lib/projector';
import { API_URL } from '@/lib/session';
import {
  asSentence,
  CAN,
  clock,
  codeOf,
  compose,
  isBuilt,
  isPicture,
  type ModelSays,
  type OpenedBuilt,
  type OpenedKeys,
  passFrom,
  readModel,
  SAYS_NOTHING,
  showIn,
  type Step,
  STEPS,
  stoppedAt,
  wordCounts,
} from '@/lib/walk';

type Phase = 'opening' | 'door' | 'waiting' | 'connecting' | 'forming' | 'live' | 'over' | 'stopped';

/** What the page shows while it asks first: where it is, the scene's whole link, and a way out. */
type Door = { place: Place; link: string; out: string };

/** The browser's video element, as far as this page uses it. */
type Picture = { srcObject: unknown; videoWidth?: number; videoHeight?: number };

/** How often the page does things, in milliseconds. A test gives shorter ones. */
export type Timing = {
  beat: number;
  tick: number;
  prompt: number;
  act: number;
  start: number;
  patience: number;
  tried: number;
};

const TIMING: Timing = {
  beat: 5000, // how often the page says it is still here
  tick: 500, // how often the clock on the screen is brought up to date
  prompt: 150, // how long the words wait for a second change before they are sent
  act: 1600, // how long a tapped action stays in the words
  start: 2500, // how often a scene that has not begun is told to begin again
  patience: 3000, // how long the model's own word that it is ready is waited for first
  tried: 1500, // how long after "Open in Safari" the page says what to do if nothing happened
};
const MOST_WAITS = 150; // about ten minutes in the line

const NOT_HERE = 'This page opens from the game. Tap “Step inside” there, and it brings you back here.';
const DID_NOT_START = 'The scene did not start. Nothing was taken for it.';

export type WalkProps = {
  /** Given by a test. Otherwise the page reads its own address and talks to the game. */
  api?: Api;
  pass?: string;
  wait?: (ms: number) => Promise<void>;
  timing?: Partial<Timing>;
  /** Given by a test: what the page would read of the browser it is in. */
  seen?: Seen;
};

type Web = {
  location?: { hash: string; pathname: string; search: string; origin?: string; href: string };
  history?: { replaceState: (state: unknown, title: string, url: string) => void };
  navigator?: {
    sendBeacon?: (url: string, body: string) => boolean;
    userAgent?: string;
    clipboard?: { writeText?: (text: string) => Promise<void> };
  };
  addEventListener?: (name: string, handler: (event: never) => void) => void;
  removeEventListener?: (name: string, handler: (event: never) => void) => void;
  TelegramWebviewProxy?: { postEvent?: unknown };
  RTCPeerConnection?: unknown;
};

const web = globalThis as unknown as Web;

/** What this page can read of the browser it is in. */
function seenHere(): Seen {
  return {
    userAgent: web.navigator?.userAgent ?? '',
    proxy: typeof web.TelegramWebviewProxy?.postEvent === 'function',
    rtc: typeof web.RTCPeerConnection === 'function',
  };
}

/** The pass in this page's address. It is taken out of the address as soon as it is read. */
function passInAddress(): string {
  const found = passFrom(web.location?.hash ?? '');
  if (found && web.history && web.location) {
    web.history.replaceState(null, '', web.location.pathname + web.location.search);
  }
  return found;
}

export default function WalkScreen(props: WalkProps) {
  const api = useMemo(() => props.api ?? new Api(API_URL), [props.api]);
  const wait = useMemo(
    () => props.wait ?? ((ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))),
    [props.wait],
  );
  const timing = useMemo(() => ({ ...TIMING, ...props.timing }), [props.timing]);
  const [phase, setPhase] = useState<Phase>('opening');
  const [words, setWords] = useState('');
  const [title, setTitle] = useState('');
  const [ahead, setAhead] = useState(0);
  const [left, setLeft] = useState(0);
  const [held, setHeld] = useState<number[]>([]);
  const [again, setAgain] = useState(false);
  const [where, setWhere] = useState('');
  const [round, setRound] = useState(0);
  // A place built at the model's maker (a world, a directed scene) has a screen of its
  // own: once the pass is traded for one, that screen has it.
  const [world, setWorld] = useState<OpenedBuilt | null>(null);
  // Asked first, inside another app's browser: nothing is traded or started while it is up.
  const [door, setDoor] = useState<Door | null>(null);
  const [copied, setCopied] = useState<'' | 'yes' | 'no'>('');
  const [tried, setTried] = useState(false);
  const through = useRef(false); // the player chose to play it where they are
  const inside = useRef<'' | 'telegram' | 'app'>('');
  const saying = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(
    () => () => {
      if (saying.current) clearTimeout(saying.current);
    },
    [],
  );

  const opened = useRef<OpenedKeys | null>(null);
  const projector = useRef<Projector | null>(null);
  const video = useRef<Picture | null>(null);
  const stream = useRef<unknown>(null);
  const phaseNow = useRef<Phase>('opening');
  const endsAt = useRef(0);
  const moving = useRef({ long: 'idle', lat: 'idle' });
  const heldNow = useRef<number[]>([]);
  const promptTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const actTimers = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  // How far this try has got, and the vendor's own code for whatever last stood in the way.
  const stepNow = useRef<Step | ''>('');
  const whyNow = useRef('');
  const model = useRef<ModelSays>(SAYS_NOTHING);
  const readyAt = useRef(0);
  const askedAt = useRef(0);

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

  /** This try has got as far as ``step``. What stood in the way before is behind it. */
  const reach = useCallback((step: Step) => {
    if (STEPS.indexOf(step) > (stepNow.current ? STEPS.indexOf(stepNow.current) : -1)) {
      stepNow.current = step;
      whyNow.current = '';
    }
  }, []);

  /**
   * Tell the scene to begin, when it can. The model refuses to begin until it has taken
   * in its picture and its words, and it says when it has. So the page waits for that
   * word; if none comes it asks anyway after a moment; and it asks again, at a steady
   * pace, for as long as the scene has not begun. Asking a scene that has begun, or one
   * that is not ready, changes nothing.
   */
  const begin = useCallback(() => {
    const showing = projector.current;
    if (!showing || phaseNow.current !== 'forming' || model.current.started) return;
    const now = Date.now();
    const sure = model.current.hasImage && model.current.hasPrompt;
    if (!sure && now - readyAt.current < timing.patience) return;
    if (now - askedAt.current < timing.start) return;
    askedAt.current = now;
    void showing.command('start').catch((error: unknown) => {
      whyNow.current = codeOf(error) || whyNow.current;
    });
  }, [timing]);

  /** The scene is over for this page: let go of the picture, and tell the game. */
  const leave = useCallback(
    async (toPhase: Phase = 'over') => {
      const token = opened.current?.token;
      const showing = projector.current;
      projector.current = null;
      if (phaseNow.current !== 'stopped') go(toPhase);
      if (showing) await showing.leave();
      if (token) await api.walkLeave(token, stepNow.current, whyNow.current).catch(() => undefined);
    },
    [api, go],
  );

  const becameLive = useCallback(() => {
    if (phaseNow.current !== 'forming' && phaseNow.current !== 'connecting') return;
    const scene = opened.current;
    if (!scene) return;
    reach('picture');
    endsAt.current = Date.now() + scene.seconds * 1000;
    setLeft(scene.seconds);
    go('live');
    void api
      .walkBeat(scene.token, true, stepNow.current)
      .then((beat) => {
        if (beat.status === 'live') endsAt.current = Date.now() + beat.left * 1000;
      })
      .catch(() => undefined);
  }, [api, go, reach]);

  // -- opening, waiting for a place, joining the scene ------------------------------------------

  useEffect(() => {
    let here = true;
    (async () => {
      if (!CAN_PROJECT && !props.api) {
        stop('A scene opens in your browser, from the link the game gives you.');
        return;
      }
      if (!opened.current) {
        const seen = props.seen ?? (Platform.OS === 'web' ? seenHere() : null);
        if (seen && !through.current) {
          const place = placeOf(seen);
          inside.current = insideOf(place);
          if (asksFirst(place)) {
            // The pass is left in the address while this is asked, so that the browser's
            // own "Open in…" carries it. Nothing has been traded, and nothing is started.
            const held = props.pass ?? passFrom(web.location?.hash ?? '');
            if (!held) {
              stop(NOT_HERE);
              return;
            }
            const link = sceneLink(web.location?.origin ?? '', held);
            setDoor({ place, link, out: place.where === 'browser' ? '' : wayOut(place.phone, link) });
            go('door');
            return;
          }
        }
        const secret = props.pass ?? passInAddress();
        if (!secret) {
          stop(NOT_HERE);
          return;
        }
        try {
          const traded = await api.walkOpen(secret);
          if (isBuilt(traded)) {
            if (here) setWorld(traded);
            return;
          }
          opened.current = traded;
        } catch (error) {
          if (here) stop(error instanceof ApiError ? asSentence(error.message, NOT_HERE) : NOT_HERE);
          return;
        }
        if (!here) return;
        setTitle(opened.current.title);
      }
      const scene = opened.current;
      try {
        for (let tries = 0; here && tries < MOST_WAITS; tries += 1) {
          const answer = await api.walkEnter(scene.token, CAN, inside.current);
          if (!here) {
            // The page went while it was asking. A scene begun for it is handed straight
            // back: left to be found quiet, it would be held at the vendor meanwhile, at the
            // game's cost, and counted as a start of this player's that came to nothing.
            if (answer.status === 'go') void api.walkLeave(scene.token).catch(() => undefined);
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
          model.current = SAYS_NOTHING;
          readyAt.current = 0;
          askedAt.current = 0;
          endsAt.current = Date.now() + answer.left * 1000;
          const joined = () => {
            reach('ready');
            if (!readyAt.current) readyAt.current = Date.now();
            if (phaseNow.current === 'connecting') go('forming');
            begin();
          };
          const showing = await project(answer, {
            onStream: (found) => {
              stream.current = found;
              showIn(video.current, found);
            },
            onStatus: (status) => {
              if (status === 'ready') joined();
            },
            onMessage: (type, data) => {
              const before = model.current;
              const says = readModel(type, data, before);
              model.current = says;
              if (says.hasImage && says.hasPrompt) {
                // Its picture and its words are in: it may be told to begin at once.
                if (!(before.hasImage && before.hasPrompt)) askedAt.current = 0;
                reach('armed');
              }
              if (says.started) reach('started');
              begin();
              if (says.started && wordCounts(Platform.OS, video.current)) becameLive();
            },
            onError: (trouble) => {
              // Most often a command the model refused ("no_image"): kept, to be said if
              // the scene does not start, and asked again in a moment either way.
              whyNow.current = codeOf(trouble) || whyNow.current;
            },
          });
          if (!here) {
            await showing.leave();
            void api.walkLeave(scene.token).catch(() => undefined);
            return;
          }
          projector.current = showing;
          // The picture's line may have been open before its first word was heard.
          joined();
          return;
        }
        if (here) stop('The line did not move. Nothing was taken: open the scene again from the game.');
      } catch (error) {
        if (!here) return;
        const refused = error instanceof ApiError;
        if (!refused) whyNow.current = codeOf(error) || whyNow.current;
        await api.walkLeave(scene.token, stepNow.current, whyNow.current).catch(() => undefined);
        // The game's own word is final. Trouble on the way to the picture may be tried again.
        stop(refused ? asSentence(error.message, NOT_HERE) : DID_NOT_START, !refused, !refused);
      }
    })();
    return () => {
      here = false;
    };
  }, [api, becameLive, begin, go, props.api, props.pass, reach, round, stop, wait]);

  // -- a scene that has not begun is told to begin, and told again --------------------------------

  useEffect(() => {
    if (phase !== 'forming') return undefined;
    const asking = setInterval(begin, timing.tick);
    return () => clearInterval(asking);
  }, [begin, phase, timing]);

  // -- still here, and how long is left -----------------------------------------------------------

  useEffect(() => {
    if (phase !== 'connecting' && phase !== 'forming' && phase !== 'live') return undefined;
    const beats = setInterval(() => {
      const scene = opened.current;
      if (!scene) return;
      void api
        .walkBeat(scene.token, phaseNow.current === 'live', stepNow.current, whyNow.current)
        .then((beat) => {
          if (beat.status === 'live') endsAt.current = Date.now() + beat.left * 1000;
          else if (phaseNow.current === 'live') void leave();
          else if (beat.status === 'ready') {
            // The game ended a scene that never began: nothing was taken for it.
            const showing = projector.current;
            projector.current = null;
            void showing?.leave();
            stop(DID_NOT_START, true, true);
          } else void leave();
        })
        .catch(() => undefined);
    }, timing.beat);
    const ticks = setInterval(() => {
      if (phaseNow.current !== 'live') return;
      const seconds = Math.max(0, Math.ceil((endsAt.current - Date.now()) / 1000));
      setLeft(seconds);
      if (seconds === 0) void leave();
    }, timing.tick);
    return () => {
      clearInterval(beats);
      clearInterval(ticks);
    };
  }, [api, leave, phase, stop, timing]);

  // -- a page that is closed takes its scene with it ------------------------------------------------

  useEffect(() => {
    const bye = () => {
      const token = opened.current?.token;
      if (token && phaseNow.current !== 'over' && phaseNow.current !== 'stopped') {
        const at = stepNow.current ? { at: stepNow.current } : {};
        const why = stepNow.current && whyNow.current ? { why: whyNow.current } : {};
        web.navigator?.sendBeacon?.(`${API_URL}/v1/walk/leave`, JSON.stringify({ token, ...at, ...why }));
      }
    };
    web.addEventListener?.('pagehide', bye);
    return () => {
      web.removeEventListener?.('pagehide', bye);
      bye();
      void projector.current?.leave();
    };
  }, []);

  // -- steering ---------------------------------------------------------------------------------

  const sendWords = useCallback(() => {
    if (promptTimer.current) clearTimeout(promptTimer.current);
    promptTimer.current = setTimeout(() => {
      const scene = opened.current;
      if (!scene || phaseNow.current !== 'live') return;
      const walking = moving.current.long !== 'idle' || moving.current.lat !== 'idle';
      const prompt = compose(scene.scene, walking, heldNow.current);
      void projector.current?.command('set_prompt', { prompt }).catch(() => undefined);
    }, timing.prompt);
  }, [timing]);

  const steer = useCallback(
    (what: 'move_longitudinal' | 'move_lateral' | 'look_horizontal' | 'look_vertical', value: string) => {
      if (phaseNow.current !== 'live') return;
      void projector.current?.command(`set_${what}`, { [what]: value }).catch(() => undefined);
      if (what === 'move_longitudinal' || what === 'move_lateral') {
        const key = what === 'move_longitudinal' ? 'long' : 'lat';
        const was = moving.current.long !== 'idle' || moving.current.lat !== 'idle';
        moving.current = { ...moving.current, [key]: value };
        const is = moving.current.long !== 'idle' || moving.current.lat !== 'idle';
        if (was !== is) sendWords();
      }
    },
    [sendWords],
  );

  const act = useCallback(
    (index: number) => {
      if (phaseNow.current !== 'live') return;
      const release = () => {
        actTimers.current.delete(index);
        heldNow.current = heldNow.current.filter((one) => one !== index);
        setHeld([...heldNow.current]);
        sendWords();
      };
      const running = actTimers.current.get(index);
      if (running) clearTimeout(running);
      if (!heldNow.current.includes(index)) {
        heldNow.current = [...heldNow.current, index];
        setHeld([...heldNow.current]);
        sendWords();
      }
      actTimers.current.set(index, setTimeout(release, timing.act));
    },
    [sendWords, timing],
  );

  useEffect(() => {
    if (phase !== 'live') return undefined;
    const keys: Record<string, [Parameters<typeof steer>[0], string]> = {
      w: ['move_longitudinal', 'forward'],
      s: ['move_longitudinal', 'back'],
      a: ['move_lateral', 'strafe_left'],
      d: ['move_lateral', 'strafe_right'],
      ArrowLeft: ['look_horizontal', 'left'],
      ArrowRight: ['look_horizontal', 'right'],
      ArrowUp: ['look_vertical', 'up'],
      ArrowDown: ['look_vertical', 'down'],
    };
    const down = (event: { key: string; repeat?: boolean; preventDefault: () => void }) => {
      if (event.repeat) return;
      const found = keys[event.key.length === 1 ? event.key.toLowerCase() : event.key];
      if (found) {
        steer(found[0], found[1]);
        event.preventDefault();
      } else if (/^[1-4]$/.test(event.key)) act(Number(event.key) - 1);
    };
    const up = (event: { key: string }) => {
      const found = keys[event.key.length === 1 ? event.key.toLowerCase() : event.key];
      if (found) steer(found[0], 'idle');
    };
    web.addEventListener?.('keydown', down as (event: never) => void);
    web.addEventListener?.('keyup', up as (event: never) => void);
    return () => {
      web.removeEventListener?.('keydown', down as (event: never) => void);
      web.removeEventListener?.('keyup', up as (event: never) => void);
    };
  }, [act, phase, steer]);

  // -- what is on the screen ----------------------------------------------------------------------

  const hold = (what: Parameters<typeof steer>[0], value: string, label: string, sign: string, id: string) => (
    <Pressable
      key={id}
      testID={id}
      accessibilityRole="button"
      accessibilityLabel={label}
      onPressIn={() => steer(what, value)}
      onPressOut={() => steer(what, 'idle')}
      style={({ pressed }) => [styles.key, pressed && styles.keyDown]}>
      <Text style={styles.keyText}>{sign}</Text>
    </Pressable>
  );

  // One function for as long as the page lives. A new one at every redraw would be handed
  // the element again each time, and the element its stream again with it.
  const hang = useCallback((found: Picture | null) => {
    video.current = found;
    showIn(found, stream.current);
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

  if (world) {
    return (
      <WalkWorld
        opened={world}
        api={api}
        wait={wait}
        timing={props.timing}
        tested={Boolean(props.api)}
        inside={inside.current}
      />
    );
  }
  const asking = door ? doorWords(door.place) : null;
  const scene = opened.current;
  return (
    <View style={styles.stage}>
      {picture}
      {phase === 'live' && scene ? (
        <View style={styles.hud} pointerEvents="box-none">
          <View style={styles.top}>
            <Text testID="walk-left" style={[styles.pill, left <= 10 && styles.pillLow]}>
              {clock(left)}
            </Text>
            <Pressable testID="walk-leave" accessibilityRole="button" onPress={() => void leave()}>
              <Text style={styles.pill}>Leave</Text>
            </Pressable>
          </View>
          <View style={styles.bottom} pointerEvents="box-none">
            <View style={styles.acts}>
              {scene.scene.acts.map((one, index) => (
                <Pressable
                  key={one.label}
                  testID={`walk-act-${index}`}
                  accessibilityRole="button"
                  onPress={() => act(index)}
                  style={[styles.act, held.includes(index) && styles.actHeld]}>
                  <Text style={[styles.actText, held.includes(index) && styles.actTextHeld]}>{one.label}</Text>
                </Pressable>
              ))}
            </View>
            <View style={styles.pads} pointerEvents="box-none">
              <View style={styles.pad}>
                <View style={styles.row}>{hold('move_longitudinal', 'forward', 'Walk forward', '▲', 'walk-forward')}</View>
                <View style={styles.row}>
                  {hold('move_lateral', 'strafe_left', 'Step left', '◀', 'walk-step-left')}
                  {hold('move_longitudinal', 'back', 'Walk back', '▼', 'walk-back')}
                  {hold('move_lateral', 'strafe_right', 'Step right', '▶', 'walk-step-right')}
                </View>
              </View>
              <View style={styles.pad}>
                <View style={styles.row}>{hold('look_vertical', 'up', 'Look up', '⤒', 'look-up')}</View>
                <View style={styles.row}>
                  {hold('look_horizontal', 'left', 'Look left', '↶', 'look-left')}
                  {hold('look_vertical', 'down', 'Look down', '⤓', 'look-down')}
                  {hold('look_horizontal', 'right', 'Look right', '↷', 'look-right')}
                </View>
              </View>
            </View>
          </View>
        </View>
      ) : null}
      {phase !== 'live' ? (
        <View style={styles.curtain}>
          <View style={styles.words}>
            {title ? <Muted>{title}</Muted> : null}
            {phase === 'opening' ? <Busy label="Opening your scene" /> : null}
            {phase === 'door' && door && asking ? (
              <>
                <Title>{asking.title}</Title>
                <Body testID="walk-status">{asking.body}</Body>
                {door.out ? (
                  <Button
                    kind="accent"
                    testID="walk-out"
                    label={`Open in ${browserName(door.place.phone)}`}
                    onPress={() => {
                      if (web.location) web.location.href = door.out;
                      // If the phone took it, this page is no longer looked at. If it did
                      // not, the other ways out are said plainly.
                      if (saying.current) clearTimeout(saying.current);
                      saying.current = setTimeout(() => setTried(true), timing.tried);
                    }}
                  />
                ) : null}
                {tried ? (
                  <Muted testID="walk-tried">
                    If nothing happened, copy the link and paste it into {browserName(door.place.phone)}.
                  </Muted>
                ) : null}
                <Button
                  testID="walk-copy"
                  label={copied === 'yes' ? 'Copied' : 'Copy the link'}
                  onPress={() => {
                    const write = web.navigator?.clipboard?.writeText;
                    if (!write) {
                      setCopied('no');
                      return;
                    }
                    write
                      .call(web.navigator?.clipboard, door.link)
                      .then(() => setCopied('yes'))
                      .catch(() => setCopied('no'));
                  }}
                />
                {copied === 'yes' ? (
                  <Muted testID="walk-copied">
                    Paste it into {browserName(door.place.phone)}. It opens once, and for two minutes: if it has
                    run out, tap “Step inside” in the game again.
                  </Muted>
                ) : null}
                {copied === 'no' ? <Muted testID="walk-copied">It could not be copied here.</Muted> : null}
                {asking.menu ? <Muted>{asking.menu}</Muted> : null}
                {door.place.can ? (
                  <Button
                    testID="walk-here"
                    label="Play it here"
                    onPress={() => {
                      through.current = true;
                      setDoor(null);
                      go('opening');
                      setRound((n) => n + 1);
                    }}
                  />
                ) : null}
              </>
            ) : null}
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
            {phase === 'forming' ? <Busy label="The place is taking shape" /> : null}
            {phase === 'over' ? (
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
                      go('opening');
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
  acts: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two, justifyContent: 'center' },
  act: {
    backgroundColor: 'rgba(18,20,27,0.72)',
    borderColor: Colors.line,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: 12,
    minHeight: 44,
    paddingVertical: Spacing.two,
    paddingHorizontal: Spacing.three,
    justifyContent: 'center',
  },
  actHeld: { backgroundColor: Colors.accent },
  actText: { color: Colors.text, fontSize: 15, fontFamily: Fonts.sansBold },
  actTextHeld: { color: Colors.onAccent },
  pads: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end' },
  pad: { gap: Spacing.one, alignItems: 'center' },
  row: { flexDirection: 'row', gap: Spacing.one },
  key: {
    width: 52,
    height: 52,
    borderRadius: 12,
    backgroundColor: 'rgba(18,20,27,0.72)',
    borderColor: Colors.line,
    borderWidth: StyleSheet.hairlineWidth,
    alignItems: 'center',
    justifyContent: 'center',
  },
  keyDown: { backgroundColor: Colors.accent },
  keyText: { color: Colors.text, fontFamily: Fonts.sans, fontSize: 20 },
  curtain: {
    ...FILL,
    backgroundColor: 'rgba(18,20,27,0.94)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: Spacing.four,
  },
  words: { maxWidth: 520, gap: Spacing.three },
});
