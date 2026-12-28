/**
 * A scene's sound, as far as its page can know of it.
 *
 * The page does not play a scene's sound. The vendor's code does, through a player of its
 * own that the page never sees: the picture the page holds is handed a stream with no
 * sound in it, so nothing about that picture (muted or not) says anything of the sound.
 * What the page can know is whether a sound track came at all, by watching the
 * connections the browser opens while a scene is on it. And it can do one thing: turn the
 * tracks that came off, and on again.
 *
 * A browser may keep a page silent until somebody has touched it. The vendor's code asks
 * again at the next tap anywhere on the page, so a scene nobody has touched yet is one tap
 * from being heard. The browser does not say which it did.
 */

/** A track, as far as this file uses one. */
export type SoundTrack = { kind?: string; enabled: boolean; readyState?: string };

type Heard = { track?: SoundTrack } | null | undefined;
type Connection = { addEventListener: (name: 'track', hear: (event: Heard) => void) => void };
type Maker = (new (...given: unknown[]) => Connection) & { prototype: object };

export type SoundScope = { RTCPeerConnection?: unknown };

export type Ear = {
  /** Whether a sound track has reached the page, and has not ended. */
  heard: () => boolean;
  /** The sound tracks that are here now. */
  tracks: () => SoundTrack[];
  /** Turn the scene's sound off, or on again: for the tracks here, and any still to come. */
  set: (on: boolean) => void;
  /** Stop watching, and leave the browser as it was found. */
  close: () => void;
};

/**
 * Watch for sound from now on. Every connection the browser opens until ``close`` is made
 * by the browser's own constructor, exactly as it would have been: only a listener is
 * added, for the tracks that arrive on it.
 */
export function listen(scope: SoundScope = globalThis as SoundScope): Ear {
  const native = scope.RTCPeerConnection as Maker | undefined;
  const here = new Set<SoundTrack>();
  let on = true;
  let open = true;
  const take = (event: Heard) => {
    const track = event?.track;
    if (!open || !track || track.kind !== 'audio') return;
    if (!on) track.enabled = false;
    here.add(track);
  };
  let watched: unknown = null;
  if (typeof native === 'function') {
    const maker = function (this: unknown, ...given: unknown[]) {
      const made = Reflect.construct(native, given, new.target ?? maker) as Connection;
      try {
        made.addEventListener('track', take);
      } catch {
        // A connection that cannot be listened to is left exactly as it was made.
      }
      return made;
    };
    maker.prototype = native.prototype;
    Object.setPrototypeOf(maker, native);
    watched = maker;
    scope.RTCPeerConnection = maker;
  }
  const tracks = () => [...here].filter((track) => track.readyState !== 'ended');
  return {
    heard: () => tracks().length > 0,
    tracks,
    set: (next) => {
      on = next;
      for (const track of here) track.enabled = next;
    },
    close: () => {
      open = false;
      here.clear();
      if (watched && scope.RTCPeerConnection === watched) scope.RTCPeerConnection = native;
    },
  };
}
