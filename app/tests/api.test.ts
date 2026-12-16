import { Api, ApiError, type Turn } from '@/lib/api';

type Call = { url: string; method: string; body: unknown; headers: Record<string, string> };

function fakeFetch(answers: { status: number; body: unknown }[]) {
  const calls: Call[] = [];
  const fetcher = (async (url: string, init: RequestInit) => {
    calls.push({
      url,
      method: init.method ?? 'GET',
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      headers: init.headers as Record<string, string>,
    });
    const answer = answers.shift();
    if (!answer) throw new Error('nothing was expected');
    return { ok: answer.status < 400, status: answer.status, json: async () => answer.body } as Response;
  }) as unknown as typeof fetch;
  return { fetcher, calls };
}

const scene: Turn = {
  id: 'x',
  seq: 3,
  status: 'done',
  reply: {
    kind: 'scene', text: 'Rain.', dice: '', status: '', hint: '', say: '', pin: '', title: '', goal: '',
    hero: '', stats: '', round: '', aside: false, toast: '', ask: false, placeholder: '', media: '',
    url: '', open: '', choices: [],
  },
};

test('a move is sent with an id of its own, the session token and the app version', async () => {
  const { fetcher, calls } = fakeFetch([{ status: 200, body: scene }]);
  const api = new Api('http://game', fetcher);
  api.token = 'secret';
  const turn = await api.move({ kind: 'text', text: 'open the door' }, undefined, 'my-id-00001');
  expect(turn.status).toBe('done');
  expect(calls[0].url).toBe('http://game/v1/turns');
  expect(calls[0].body).toEqual({ id: 'my-id-00001', kind: 'text', text: 'open the door' });
  expect(calls[0].headers.Authorization).toBe('Bearer secret');
  expect(calls[0].headers['X-App-Version']).toMatch(/^\d+\.\d+\.\d+$/);
});

test('while the game is still writing, the same turn is asked for again by its id', async () => {
  const { fetcher, calls } = fakeFetch([
    { status: 202, body: { id: 'my-id-00002', status: 'pending', progress: '🎲 rolling' } },
    { status: 202, body: { id: 'my-id-00002', status: 'pending', progress: '' } },
    { status: 200, body: scene },
  ]);
  const heard: string[] = [];
  const api = new Api('http://game', fetcher, async () => undefined);
  const turn = await api.move({ kind: 'tap', data: 'c1:3:1' }, (text) => heard.push(text), 'my-id-00002');
  expect(turn.status).toBe('done');
  expect(calls.map((call) => `${call.method} ${call.url}`)).toEqual([
    'POST http://game/v1/turns',
    'GET http://game/v1/turns/my-id-00002',
    'GET http://game/v1/turns/my-id-00002',
  ]);
  expect(heard).toEqual(['🎲 rolling']); // what the game said meanwhile is passed on
});

test('a refusal is an error with the reason the game gave, and no connection is its own kind', async () => {
  const { fetcher } = fakeFetch([{ status: 426, body: { error: 'update_needed', message: 'update it' } }]);
  const api = new Api('http://game', fetcher);
  await expect(api.home()).rejects.toMatchObject({ status: 426, code: 'update_needed', message: 'update it' });
  const offline = new Api('http://game', (async () => {
    throw new TypeError('network');
  }) as unknown as typeof fetch);
  await expect(offline.home()).rejects.toBeInstanceOf(ApiError);
  await expect(offline.home()).rejects.toMatchObject({ status: 0, code: 'offline' });
});

test("the game's own pictures are relative to it, and a vendor's are whole", () => {
  const api = new Api('http://game');
  expect(api.absolute('/v1/art/silent-bell/opening.jpg')).toBe('http://game/v1/art/silent-bell/opening.jpg');
  expect(api.absolute('https://files.example/a.jpg')).toBe('https://files.example/a.jpg');
});

test("a group's table is asked for by name, and the player's own by none", async () => {
  const { fetcher, calls } = fakeFetch([
    { status: 200, body: { story: null } },
    { status: 200, body: { story: null } },
    { status: 200, body: { version: '0.1.0', telegram: '', ios: '', devices: false } },
  ]);
  const api = new Api('http://game', fetcher);
  await api.table();
  await api.table('tb_0123456789abcdef');
  expect((await api.site()).devices).toBe(false);
  expect(calls.map((call) => call.url)).toEqual([
    'http://game/v1/table',
    'http://game/v1/table?at=tb_0123456789abcdef',
    'http://game/v1/site',
  ]);
});
