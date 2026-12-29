/** What the component tests share: a stand-in game that answers by route. */

import { Api } from '@/lib/api';

export type Call = {
  url: string;
  method: string;
  body: Record<string, unknown> | undefined;
  auth: string;
  /** What was sent that is not words: a file, as it was handed over. */
  file?: unknown;
  kind?: string;
};

/** A game that answers by route, and remembers what it was asked. */
export function game(answers: Record<string, { status: number; body: unknown }[]>) {
  const calls: Call[] = [];
  const fetcher = (async (url: string, init: RequestInit) => {
    const method = init.method ?? 'GET';
    const headers = init.headers as Record<string, string>;
    const words = typeof init.body === 'string';
    calls.push({
      url,
      method,
      body: words ? JSON.parse(String(init.body)) : undefined,
      auth: headers.Authorization ?? '',
      ...(init.body && !words ? { file: init.body, kind: headers['Content-Type'] } : {}),
    });
    const answer = answers[`${method} ${url.replace('http://game', '')}`]?.shift();
    if (!answer) throw new TypeError('no connection');
    return { ok: answer.status < 400, status: answer.status, json: async () => answer.body } as Response;
  }) as unknown as typeof fetch;
  return { api: new Api('http://game', fetcher), calls };
}
