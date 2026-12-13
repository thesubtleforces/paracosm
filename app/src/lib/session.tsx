/**
 * Who is playing, for every screen: the API client, whether the first-run agreement has
 * been given, and how to sign in.
 */

import { createContext, type PropsWithChildren, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { Api, ApiError, type Site } from '@/lib/api';
import { declaredAge } from '@/lib/apple';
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
  problem: string;
  agree: () => Promise<void>;
  retry: () => void;
  signOut: () => Promise<void>;
  /** Clear everything the app keeps on this device: the account was deleted. */
  wipe: () => Promise<void>;
  takeCode: () => string;
};

/** Everything the app keeps on a device. */
const KEPT = ['paracosm.token', 'paracosm.install', 'paracosm.agreed', 'paracosm.age'];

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
        const source = startCode();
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

  const value = useMemo<Session>(
    () => ({
      api,
      state,
      inTelegram,
      table,
      code,
      site,
      problem,
      agree: async () => {
        await write('paracosm.agreed', '1');
        setState('loading');
        setAttempt((n) => n + 1);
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
    [api, state, inTelegram, table, code, site, problem],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
