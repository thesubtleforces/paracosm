/**
 * What the page can know of a scene's sound: whether a sound track came, by watching the
 * connections the browser opens while a scene is on it. A browser's own connection is
 * stood in for here: nothing in this file has been heard.
 */
import { listen, type SoundTrack } from '@/lib/sound';

type Hear = (event: { track?: SoundTrack } | null) => void;

/** A stand-in for the browser's connection: what it was made with, and who listens to it. */
class Connection {
  static made: Connection[] = [];
  static certificate() {
    return 'a certificate';
  }
  hears: Hear[] = [];
  constructor(public given?: unknown) {
    Connection.made.push(this);
  }
  addEventListener(name: string, hear: Hear) {
    if (name === 'track') this.hears.push(hear);
  }
  arrives(track: SoundTrack | undefined) {
    for (const hear of this.hears) hear(track ? { track } : null);
  }
}

const sound = (): SoundTrack => ({ kind: 'audio', enabled: true, readyState: 'live' });
const scopeWith = (maker: unknown = Connection) => ({ RTCPeerConnection: maker });
type Maker = new (given?: unknown) => Connection;

beforeEach(() => {
  Connection.made = [];
});

test('a connection opened while a scene is on is the browser’s own, made as it was asked for', () => {
  const scope = scopeWith();
  const ear = listen(scope);
  expect(scope.RTCPeerConnection).not.toBe(Connection);
  const Made = scope.RTCPeerConnection as unknown as Maker & typeof Connection;
  const one = new Made({ iceServers: [] });
  expect(one).toBeInstanceOf(Connection);
  expect(Object.getPrototypeOf(one)).toBe(Connection.prototype);
  expect(one.given).toEqual({ iceServers: [] });
  expect(Connection.made).toEqual([one]);
  // What the browser's constructor carries of its own is still there to be asked for.
  expect(Made.certificate()).toBe('a certificate');
  expect(Made.prototype).toBe(Connection.prototype);
  expect(one.hears).toHaveLength(1);
  ear.close();
});

test('a class built on the watched constructor is still itself', () => {
  // Code that wraps the browser's connection in a class of its own gets its own class back.
  const scope = scopeWith();
  const ear = listen(scope);
  class Theirs extends (scope.RTCPeerConnection as unknown as Maker) {
    own() {
      return 'theirs';
    }
  }
  const one = new Theirs('given');
  expect(one).toBeInstanceOf(Theirs);
  expect(one).toBeInstanceOf(Connection);
  expect(one.own()).toBe('theirs');
  const track = sound();
  one.arrives(track);
  expect(ear.heard()).toBe(true);
  ear.close();
});

test('a sound track that arrives is heard of, and a picture’s track is not', () => {
  const scope = scopeWith();
  const ear = listen(scope);
  const one = new (scope.RTCPeerConnection as unknown as Maker)();
  expect(ear.heard()).toBe(false);
  one.arrives({ kind: 'video', enabled: true, readyState: 'live' });
  one.arrives(undefined);
  expect(ear.heard()).toBe(false);
  const track = sound();
  one.arrives(track);
  expect(ear.heard()).toBe(true);
  expect(ear.tracks()).toEqual([track]);
  // The same track told of twice is one track, and one that has ended is not sound.
  expect(ear.nth()).toBe(1);
  one.arrives(track);
  expect(ear.tracks()).toHaveLength(1);
  expect(ear.nth()).toBe(1);
  track.readyState = 'ended';
  expect(ear.heard()).toBe(false);
  expect(ear.tracks()).toEqual([]);
  // A new track, as a scene that makes a new connection brings, is counted as a new one.
  one.arrives(sound());
  expect(ear.heard()).toBe(true);
  expect(ear.nth()).toBe(2);
  ear.close();
});

test('sound is turned off and on for the tracks that are here, and for any still to come', () => {
  const scope = scopeWith();
  const ear = listen(scope);
  const one = new (scope.RTCPeerConnection as unknown as Maker)();
  const first = sound();
  one.arrives(first);
  expect(first.enabled).toBe(true); // a track is left as it came until somebody asks
  ear.set(false);
  expect(first.enabled).toBe(false);
  const later = sound();
  new (scope.RTCPeerConnection as unknown as Maker)().arrives(later);
  expect(later.enabled).toBe(false);
  ear.set(true);
  expect([first.enabled, later.enabled]).toEqual([true, true]);
  const last = sound();
  one.arrives(last);
  expect(last.enabled).toBe(true);
  ear.close();
});

test('closing leaves the browser as it was found, and hears nothing more', () => {
  const scope = scopeWith();
  const ear = listen(scope);
  const one = new (scope.RTCPeerConnection as unknown as Maker)();
  one.arrives(sound());
  ear.close();
  expect(scope.RTCPeerConnection).toBe(Connection);
  expect(ear.heard()).toBe(false);
  const late = sound();
  one.arrives(late);
  expect(ear.heard()).toBe(false);
  ear.set(false);
  expect(late.enabled).toBe(true);
});

test('a constructor somebody else has put in its place meanwhile is left where it is', () => {
  const scope = scopeWith();
  const ear = listen(scope);
  class Theirs extends Connection {}
  scope.RTCPeerConnection = Theirs;
  ear.close();
  expect(scope.RTCPeerConnection).toBe(Theirs);
});

test('where the browser has no such connection, there is nothing to watch and nothing is changed', () => {
  for (const nothing of [undefined, null, 'RTCPeerConnection', {}]) {
    const scope = { RTCPeerConnection: nothing as unknown };
    const ear = listen(scope);
    expect(scope.RTCPeerConnection).toBe(nothing);
    expect(ear.heard()).toBe(false);
    ear.set(false);
    ear.close();
    expect(scope.RTCPeerConnection).toBe(nothing);
  }
});

test('a connection that cannot be listened to is still handed back, as it was made', () => {
  class Deaf extends Connection {
    addEventListener(): never {
      throw new Error('no listening here');
    }
  }
  const scope = scopeWith(Deaf);
  const ear = listen(scope);
  const one = new (scope.RTCPeerConnection as unknown as Maker)('given');
  expect(one).toBeInstanceOf(Deaf);
  expect(one.given).toBe('given');
  expect(ear.heard()).toBe(false);
  ear.close();
});

test('the browser’s own scope is the one watched when none is named', () => {
  const page = globalThis as { RTCPeerConnection?: unknown };
  const before = page.RTCPeerConnection;
  page.RTCPeerConnection = Connection;
  try {
    const ear = listen();
    expect(page.RTCPeerConnection).not.toBe(Connection);
    const track = sound();
    new (page.RTCPeerConnection as unknown as Maker)().arrives(track);
    expect(ear.heard()).toBe(true);
    ear.close();
    expect(page.RTCPeerConnection).toBe(Connection);
  } finally {
    page.RTCPeerConnection = before;
  }
});
