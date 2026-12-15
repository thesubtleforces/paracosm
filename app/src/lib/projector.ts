/**
 * What shows a scene's moving picture. On a phone's own build there is nothing here: a
 * scene opens in the browser, and the video vendor's code is in the web build alone
 * (projector.web.ts). The site build and the iPhone check both hold it to that.
 */

export type Go = { jwt: string; session: string; model: string };

export type Watch = {
  /** The moving picture has arrived: something a <video> can show. */
  onStream: (stream: unknown) => void;
  /** disconnected | connecting | waiting | ready */
  onStatus: (status: string) => void;
  /** Something the model said: "state", "conditions_ready", "generation_started". */
  onMessage: (type: string, data: unknown) => void;
  /**
   * Something went wrong that did not end the connection, most often a command the model
   * refused. ``operation`` is the call ("sendCommand"), ``code`` the vendor's own short
   * code for it ("no_image").
   */
  onError: (trouble: { operation: string; code: string }) => void;
};

export type Projector = {
  command: (name: string, data?: Record<string, unknown>) => Promise<void>;
  leave: () => Promise<void>;
};

export const CAN_PROJECT = false;

export async function project(_go: Go, _watch: Watch): Promise<Projector> {
  throw new Error('A scene opens in a browser.');
}
