/**
 * Who is playing, for every screen: the API client, whether the first-run agreement has
 * been given, and how to sign in.
 */

import { createContext, type PropsWithChildren, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { Api, ApiError } from '@/lib/api';
import { forget, installSecret, read, write } from '@/lib/store';
import { startCode, telegramInitData } from '@/lib/telegram';

export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://127.0.0.1:8787';

type Session = {
  api: Api;
  /** loading: finding out. consent: the first-run agreement is needed. ready. failed. */
  state: 'loading' | 'consent' | 'ready' | 'failed';
  /** Opened inside Telegram: the app shows the chat's story and plays nothing. */
  inTelegram: boolean;
  /** A start code the app was opened with, used once. */
  code: string;
  problem: string;
  agree: () => Promise<void>;
  retry: () => void;
  signOut: () => Promise<void>;
  takeCode: () => string;
};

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
  const [code, setCode] = useState('');
  const [attempt, setAttempt] = useState(0);

  const signIn = useCallback(async () => {
    const initData = telegramInitData();
    if (initData) {
      setInTelegram(true);
      await api.signInTelegram(initData);
      return;
    }
    const source = startCode();
    setCode(source);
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
  }, [api]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        // Inside Telegram the player has already agreed, in the chat.
        if (!telegramInitData() && (await read('paracosm.agreed')) !== '1') {
          if (live) setState('consent');
          return;
        }
        await signIn();
        if (live) setState('ready');
      } catch (error) {
        if (!live) return;
        setProblem(error instanceof Error ? error.message : 'Something went wrong.');
        setState('failed');
      }
    })();
    return () => {
      live = false;
    };
  }, [signIn, attempt]);

  const value = useMemo<Session>(
    () => ({
      api,
      state,
      inTelegram,
      code,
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
      takeCode: () => {
        const taken = code;
        if (taken) setCode('');
        return taken;
      },
    }),
    [api, state, inTelegram, code, problem],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
