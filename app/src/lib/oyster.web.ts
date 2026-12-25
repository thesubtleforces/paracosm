/**
 * What runs a world to step into, in a browser: the vendors' own code for HappyOyster, and
 * with projector.web.ts the only files in the app that hold any of it.
 *
 * The page is handed a token that reaches one scene, already started by the engine, and
 * nothing else. This follows the vendor's own example app step by step: join the scene,
 * wait for its world to be built, open its picture, and then hold a direction to walk in,
 * a direction to look in and an action for as long as the player holds them. The kit
 * sends what is held again every third of a second by itself, because the model takes one
 * command for each piece of picture it makes.
 *
 * The world is normally begun by the engine, as the scene is made, with its picture
 * already handed over: its building is on the vendor's clock, and that way it starts
 * before this page has found its way in. If the model knows of no world when the page
 * joins, the page builds it itself, the way the vendor's example does. It says which
 * happened, so that the game's maker can see it.
 *
 * A directed scene (the same maker's other kind) is joined the same way, in the kit's
 * directing mode. It is not steered: it plays its opening shot, and is told what happens
 * next one sentence at a time, when its player taps an act.
 *
 * Leaving closes this page's connection only. Ending the scene is the engine's to do.
 *
 * The kit is imported here in the ordinary way, and not asked for only when it is needed.
 * It shares the vendor's base code with projector.web.ts, and the bundler puts whatever two
 * separately loaded files share into the one file every page of the site loads. Imported
 * here, all of it stays in the scene's own files, which only the scene's page asks for.
 * The kit's own heavy half, the live-video code, it loads by itself when a world is opened.
 */

import { HappyOysterModel } from '@reactor-models/happy-oyster';

import type { Traveller, WorldNeeds } from './oyster';
import { BUILT_BY_PAGE, type MomentWords, refusalCode, type WorldWords } from './walk';

export type { Traveller, WorldGo, WorldNeeds, WorldWatch } from './oyster';

export const CAN_TRAVEL = true;

/** How long the page looks for a world the engine began, before it builds one itself. */
const BEGUN_BY_NOW = 4000;
/** How long a build is waited for here. The engine ends a scene that takes longer itself. */
const BUILD_PATIENCE = 150_000;
/** How long one of a world's own actions is held: the vendor's example holds as long. */
const ACT_FOR = 1200;

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** A list the vendor sent, or none: what it sends is read, never trusted to be there. */
const listed = (found: unknown): unknown[] => (Array.isArray(found) ? found : []);

/** The short code an error or a refusal carries, when it carries one. */
function codeIn(trouble: unknown): string {
  const found = (trouble as { code?: unknown } | null | undefined)?.code;
  return typeof found === 'string' || typeof found === 'number' ? String(found) : '';
}

/** Whether these are a directed scene's words: it is asked for how it is filmed. */
function isMoment(words: WorldWords | MomentWords): words is MomentWords {
  return 'layout' in words;
}

/** One of the words the model's maker knows, or none: nothing else is ever sent. */
function oneOf<T extends string>(said: string, known: readonly T[]): T | undefined {
  return known.find((one) => one === said);
}

export async function travel(needs: WorldNeeds): Promise<Traveller> {
  if (needs.go.standin) return standIn(needs);
  const { go, words, watch } = needs;
  const directed = isMoment(words);
  const model = new HappyOysterModel({
    mode: directed ? 'directing' : 'adventure',
    videoElement: needs.video as HTMLVideoElement,
    logLevel: 'off',
  });
  let over = false;
  const ended = () => {
    if (over) return;
    over = true;
    watch.onOver();
  };
  model.onActionError((refused) => watch.onTrouble(refused.code));
  model.onTravelError((trouble) => watch.onTrouble(codeIn(trouble)));
  model.on('error', (trouble) => watch.onTrouble(codeIn(trouble)));
  model.onTravelState((state) => {
    const said = state as { character_actions?: unknown; environment_actions?: unknown } | null;
    watch.onVerbs([...listed(said?.character_actions), ...listed(said?.environment_actions)]);
  });
  model.onTravelStatusChanged((status) => {
    if (status === 'completed') ended();
  });

  await model.connect(go.jwt, { sessionId: go.session, maxAttempts: 2 });
  watch.onStep('ready');
  // Once the page is in, a scene that drops is over for it: nothing here joins twice.
  model.onPhaseChanged((phase) => {
    if (phase === 'ended' || phase === 'failed') ended();
  });

  let world = model.worldState;
  const lookUntil = Date.now() + BEGUN_BY_NOW;
  while ((!world || world.phase === 'no_world') && Date.now() < lookUntil) {
    await pause(700);
    world = (await model.requestState()) ?? model.worldState;
  }
  watch.onStep('building');
  if (!world || world.phase === 'no_world') {
    // The model knows of no world: the word the engine sent with the scene was not taken.
    watch.onTrouble(BUILT_BY_PAGE);
    const picture = await needs.still();
    // Each kind is asked for in its own way, as the engine asks (media/walk.py, asked_of).
    const asked = isMoment(words)
      ? {
          prompt: words.prompt,
          layout: oneOf(words.layout, ['Stable', 'Fast'] as const),
          narrative: oneOf(words.narrative, ['Calm', 'Dramatic', 'Normal'] as const),
          resolution: oneOf(words.resolution, ['480p', '720p'] as const),
          firstFrameImage: picture,
        }
      : {
          prompt: words.prompt,
          perspective: words.perspective === 'first_person' ? ('first_person' as const) : ('third_person' as const),
          firstFrameImage: picture,
        };
    await model.createWorld(asked as Parameters<typeof model.createWorld>[0]);
  } else if (world.phase !== 'ready' && world.phase !== 'traveling') {
    await built(model);
  }
  watch.onStep('built');
  watch.onStep('started');
  await model.startTravel();

  let acting: ReturnType<typeof setTimeout> | null = null;
  const send = (held: Parameters<typeof model.hold>[0]) => void model.hold(held).catch(() => undefined);
  // An action the model will not take is said: a press that does nothing is otherwise
  // never heard of. (The page hands actions over in the spelling the kit knows them by.)
  const press = (action: string) =>
    void model.hold({ interaction: action }).catch((refused) => watch.onRefused(refusalCode(codeIn(refused))));
  return {
    steer: (way, gaze) => send({ translation: way, rotation: gaze }),
    hold: (action) => (action ? press(action) : send({ interaction: 'None' })),
    act: (verb) => {
      if (acting) return; // one at a time, as the vendor's own example does
      press(verb);
      acting = setTimeout(() => {
        acting = null;
        send({ interaction: 'None' });
      }, ACT_FOR);
    },
    rest: () => void model.stop().catch(() => undefined),
    direct: async (sentence) => {
      // The scene takes a sentence or it does not, and says so. One it will not take is
      // said with its own short code, as a press that does nothing is.
      try {
        const taken = await model.instruct(sentence);
        if (!taken.accepted) watch.onRefused(refusalCode('NOT_ACCEPTED'));
        return taken.accepted;
      } catch (refused) {
        watch.onRefused(refusalCode(codeIn(refused)));
        return false;
      }
    },
    leave: async () => {
      over = true;
      if (acting) clearTimeout(acting);
      try {
        await model.disconnect();
      } catch {
        // already gone
      }
    },
  };
}

type Model = {
  worldState: { phase: string } | null;
  onWorldState: (handler: (state: { phase: string }) => void) => () => void;
  onActionError: (handler: (refused: { code: string; message: string }) => void) => () => void;
};

/** Wait for a world that is being built: until it is ready, or is known to have failed. */
function built(model: Model): Promise<void> {
  return new Promise((resolve, reject) => {
    const done = (how: () => void) => {
      clearTimeout(patience);
      offState();
      offRefusal();
      how();
    };
    const patience = setTimeout(
      () => done(() => reject(Object.assign(new Error('the world took too long'), { code: 'BUILD_TIMEOUT' }))),
      BUILD_PATIENCE,
    );
    const judge = (state: { phase: string } | null) => {
      if (state?.phase === 'ready' || state?.phase === 'traveling') done(resolve);
      else if (state?.phase === 'failed')
        done(() => reject(Object.assign(new Error('the world could not be built'), { code: 'BUILD_FAILED' })));
    };
    const offState = model.onWorldState(judge);
    const offRefusal = model.onActionError((refused) =>
      done(() => reject(Object.assign(new Error(refused.message), { code: refused.code }))),
    );
    judge(model.worldState);
  });
}

// -- a world with no vendor behind it ------------------------------------------------------------

/**
 * For the game's own tests, and only when the game says it is run for them: a moving
 * picture drawn here, which answers what is held. It takes the same steps a real world
 * does, at a fraction of their length, and writes down what it is asked so that a test
 * can read it back.
 */
async function standIn({ video, words, watch }: WorldNeeds): Promise<Traveller> {
  const said = ((globalThis as { __sceneSaid?: unknown[] }).__sceneSaid ??= []);
  const element = video as HTMLVideoElement;
  watch.onStep('ready');
  await pause(250);
  watch.onStep('building');
  await pause(700);
  watch.onStep('built');
  watch.onStep('started');
  const canvas = document.createElement('canvas');
  canvas.width = 640;
  canvas.height = 360;
  const pen = canvas.getContext('2d');
  let held = { way: 'None', gaze: 'None', action: 'None' };
  let told = '';
  let frame = 0;
  const draw = () => {
    if (!pen) return;
    frame += 1;
    pen.fillStyle = '#16202b';
    pen.fillRect(0, 0, canvas.width, canvas.height);
    pen.fillStyle = '#d9a441';
    pen.fillRect(40 + ((frame * 6) % 520), 300, 60, 8);
    pen.fillStyle = '#e8e2d2';
    pen.font = '20px sans-serif';
    pen.fillText('A stand-in world', 24, 40);
    pen.font = '14px sans-serif';
    pen.fillText(words.prompt.slice(0, 70), 24, 70);
    if (isMoment(words)) pen.fillText(told ? `told: ${told.slice(0, 64)}` : 'waiting to be told', 24, 100);
    else pen.fillText(`walk ${held.way} · look ${held.gaze} · ${held.action}`, 24, 100);
  };
  draw();
  const drawing = setInterval(draw, 100);
  element.srcObject = canvas.captureStream(10);
  void element.play?.().catch(() => undefined);
  // What a real world lists, in the spelling it lists it in. A directed scene lists nothing.
  const offered = setTimeout(
    () => watch.onVerbs(isMoment(words) ? [] : ['dash', 'jump', 'crouch', 'attack', 'open_close_door']),
    400,
  );
  return {
    steer: (way, gaze) => {
      held = { ...held, way, gaze };
      said.push(['steer', way, gaze]);
    },
    hold: (action) => {
      held = { ...held, action: action || 'None' };
      said.push(['hold', action]);
    },
    act: (verb) => said.push(['act', verb]),
    rest: () => {
      held = { way: 'None', gaze: 'None', action: 'None' };
      said.push(['rest']);
    },
    direct: async (sentence) => {
      told = sentence;
      said.push(['direct', sentence]);
      return true;
    },
    leave: async () => {
      clearInterval(drawing);
      clearTimeout(offered);
      element.srcObject = null;
      said.push(['leave']);
    },
  };
}
