/**
 * What shows a scene's moving picture, in a browser: the video vendor's own code, and the
 * only file in the app that holds any of it.
 *
 * The page is handed a token that reaches one scene, already started by the engine, and
 * nothing else. It joins that scene, and it can steer it and leave it. Leaving closes
 * this page's connection only: ending the scene is the engine's to do, and it does.
 */

import { Reactor } from '@reactor-team/js-sdk';

import type { Go, Projector, Watch } from './projector';

export type { Go, Projector, Watch } from './projector';

export const CAN_PROJECT = true;

export async function project(go: Go, watch: Watch): Promise<Projector> {
  const reactor = new Reactor({ modelName: go.model, jwt: go.jwt, logLevel: 'off' });
  reactor.on('statusChanged', (status) => watch.onStatus(status));
  reactor.on('trackReceived', (_name, track, stream) => {
    if (track.kind === 'video') watch.onStream(stream);
  });
  reactor.on('message', (message) => watch.onMessage(message.type, message.data));
  reactor.on('error', (error) => watch.onError({ operation: error.operation ?? '', code: error.code ?? '' }));
  await reactor.connect(go.jwt, { sessionId: go.session, maxAttempts: 2 });
  return {
    command: async (name, data = {}) => {
      await reactor.sendCommand(name, data);
    },
    leave: async () => {
      try {
        await reactor.disconnect();
      } catch {
        // already gone
      }
    },
  };
}
