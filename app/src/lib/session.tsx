/**
 * Who is playing, for every screen: the API client, whether the first-run agreement has
 * been given, and how to sign in.
 */

import {
  createContext,
  type PropsWithChildren,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { AppState } from 'react-native';

import { Api, ApiError, type Site } from '@/lib/api';
import { declaredAge } from '@/lib/apple';
import { openedCode, pastedCode } from '@/lib/invite';
import { pushAddress, whenNotified } from '@/lib/push';
import { forget, installSecret, read, write } from '@/lib/store';
import { startCode, startParam, telegramInitData } from '@/lib/telegram';

export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://127.0.0.1:8787';

type Session = {
  api: Api;
  /**
   * loading: finding out. landing: the game is not open to this visitor here, and the
   * front page says where it can be played. consent: the first-run agreement is needed.
   * ready. failed. adults: the phone says its holder is under 18, and the game is not
   * for them.
   */
  state: 'loading' | 'landing' | 'consent' | 'ready' | 'failed' | 'adults';
  /** Opened inside Telegram: the app shows the chat's story and plays nothing. */
  inTelegram: boolean;
  /** A group's table the app was opened at from that group's chat, or ''. */
  table: string;
  /** A start code the app was opened with, used once. */
  code: string;
  /** Where the game can be played, once the front page has asked. */
  site: Site | null;
  /**
   * Counts up whenever the game may have said something while nobody was looking: the app
   * came back to the front, or a notification arrived. A screen that shows what the game
   * says looks again when it changes.
   */
  poke: number;
  /** The last notification the player tapped, for the screen that should open, or ''. */
  tapped: string;
  /** The tap has been acted on. */
  clearTapped: () => void;
  problem: string;
  agree: () => Promise<void>;
  /**
   * Take an invitation the person pasted. Returns false, and does nothing, if what they
   * pasted holds no invitation. Whether it is a good one is the game's to say.
   */
  invite: (pasted: string) => boolean;
  retry: () => void;
  signOut: () => Promise<void>;
  /** Clear everything the app keeps on this device: the account was deleted. */
  wipe: () => Promise<void>;
  takeCode: () => string;
};

/** Everything the app keeps on a device. */
const KEPT = ['paracosm.token', 'paracosm.install', 'paracosm.agreed', 'paracosm.age', 'paracosm.push.asked'];

const Context = createContext<Session | null>(null);

export function useSession(): Session {
  const found = useContext(Context);
  if (!found) throw new Error('useSession is used outside its provider');
  return found;
}

export function SessionProvider({ children, api: given }: PropsWithChildren<{ api?: Api }>) {
  const api = useMemo(() => given ?? new Api(API_URL), [given]);
  const [state, setState] = useState<Session['state']>('loading');
  const [problem, setProblem] = useState('');
  const [inTelegram, setInTelegram] = useState(false);
  const [table, setTable] = useState('');
  const [code, setCode] = useState('');
  const [site, setSite] = useState<Site | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [poke, setPoke] = useState(0);
  const [tapped, setTapped] = useState('');
  // An invitation pasted into the first screen, kept for the sign-in that follows it.
  const pasted = useRef('');

  const signIn = useCallback(
    async (source: string) => {
      const kept = await read('paracosm.token');
      if (kept) {
        api.token = kept;
        try {
          await api.home();
          return;
        } catch (error) {
          if (!(error instanceof ApiError) || error.status !== 401) throw error;
        }
      }
      const made = await api.signInDevice(await installSecret(), source);
      await write('paracosm.token', made.token);
    },
    [api],
  );

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const initData = telegramInitData();
        if (initData) {
          // Inside Telegram the player has already agreed, in the chat.
          setInTelegram(true);
          setTable(startParam());
          await api.signInTelegram(initData);
          if (live) setState('ready');
          return;
        }
        // A start code: in a browser it is in the address; a phone is opened with a link
        // of its own, or handed an invitation on its first screen.
        const source = startCode() || pasted.current || (await openedCode());
        if (!live) return;
        setCode(source);
        if ((await read('paracosm.agreed')) !== '1') {
          // Asking where the game can be played sends nothing of the visitor's.
          const facts = await api.site();
          if (!live) return;
          setSite(facts);
          setState(facts.devices || source.startsWith('inv-') ? 'consent' : 'landing');
          return;
        }
        await signIn(source);
        // Where the law has apps ask, the phone is asked its holder's age, once. Under
        // 18, the game is told, the account stops, and the game's own words are shown.
        let age = await read('paracosm.age');
        if (!age) {
          const said = await declaredAge();
          if (said.is === 'minor') {
            const told = await api.ageSignal(said.lower);
            age = told.adult ? 'adult' : 'minor';
            if (!told.adult && live) setProblem(told.message);
          } else if (said.is === 'adult') {
            age = 'adult';
          }
          if (age) await write('paracosm.age', age);
        }
        if (!live) return;
        setState(age === 'minor' ? 'adults' : 'ready');
      } catch (error) {
        if (!live) return;
        const said = error instanceof Error ? error.message : 'Something went wrong.';
        if (error instanceof ApiError && error.code === 'devices_closed') {
          // Not open to this install: the front page says where the game is.
          const facts = await api.site().catch(() => null);
          if (!live) return;
          setSite(facts);
          setProblem(
            said.includes('invitation')
              ? 'That invitation has already been used, or has ended.'
              : 'The app is not open to new players yet.',
          );
          pasted.current = ''; // whatever was pasted has had its answer
          setState('landing');
          return;
        }
        setProblem(said);
        setState('failed');
      }
    })();
    return () => {
      live = false;
    };
  }, [api, signIn, attempt]);

  const playing = state === 'ready' && !inTelegram;

  useEffect(() => {
    if (!playing) return undefined;
    // A phone whose holder has already said yes tells the game where it can be told, each
    // time the app opens: the address can change, and the game lets go of one that has
    // said nothing for a long while. Nobody is asked anything here.
    void pushAddress()
      .then((address) => (address ? api.pushOn(address) : undefined))
      .catch(() => undefined);
    const stop = whenNotified((what, opened) => {
      setPoke((n) => n + 1);
      if (opened) setTapped(what || 'story');
    });
    const front = AppState.addEventListener('change', (now) => {
      if (now === 'active') setPoke((n) => n + 1);
    });
    return () => {
      stop();
      front.remove();
    };
  }, [api, playing]);

  const value = useMemo<Session>(
    () => ({
      api,
      state,
      inTelegram,
      table,
      code,
      site,
      poke,
      tapped,
      clearTapped: () => setTapped(''),
      problem,
      agree: async () => {
        await write('paracosm.agreed', '1');
        setState('loading');
        setAttempt((n) => n + 1);
      },
      invite: (text: string) => {
        const found = pastedCode(text);
        if (!found) return false;
        pasted.current = found;
        setProblem('');
        setState('loading');
        setAttempt((n) => n + 1);
        return true;
      },
      retry: () => {
        setState('loading');
        setAttempt((n) => n + 1);
      },
      signOut: async () => {
        await forget('paracosm.token');
        api.token = '';
        setState('loading');
        setAttempt((n) => n + 1);
      },
      wipe: async () => {
        for (const key of KEPT) await forget(key);
        api.token = '';
        setState('loading');
        setAttempt((n) => n + 1);
      },
      takeCode: () => {
        const taken = code;
        if (taken) setCode('');
        return taken;
      },
    }),
    [api, state, inTelegram, table, code, site, poke, tapped, problem],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
