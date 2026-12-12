# Paracosm, the app

One Expo project. Its web build is Telegram's table view and the site; its iPhone build is
the game for one player. What it is and how it works: [`docs/design/APP.md`](../docs/design/APP.md).

## Try it in a browser

One command, after `npm install`. No keys, nothing spent, nothing kept once it stops.

```bash
npm run try
```

It starts a game of its own on stand-in models, with its doors open, and the app's
development server at `http://localhost:8081`. Ctrl-C stops both.

## Check it

```bash
npm test            # component tests
npm run typecheck   # TypeScript
npm run e2e         # builds the pages, has the game serve them, plays it in a real browser
npm run site:check  # is the build committed in ../site what the app builds now?
```

`npm run e2e` needs Python 3.11 or newer and Playwright's Chromium on the machine. It
starts what it needs and stops only what it started. `SHOTS_DIR=/some/folder npm run e2e`
also saves a picture of each screen.

## Build the site

```bash
npm run site
```

The result is plain static files in `../site`, which is committed. The game serves those
pages itself, from the same address as its API, so the build calls the API at no address
at all and one build works wherever the game lives. A server never needs Node: it gets
the files with the rest of the game. After changing the app, run `npm run site` and
commit `site/` with the change. `SKIP_EXPORT=1 npm run e2e` tests the committed pages
as they are.

To host the pages somewhere else instead, build with the API's address fixed in:
`EXPO_PUBLIC_API_URL=https://api.your-domain.example npm run export:web` (the result is
in `dist/`), set `[api] pages = ""` and name the pages' address in `[api] origins`.

## Other commands

| Command | What it does |
| --- | --- |
| `npm run legal` | Rewrites `src/content/legal.ts` from `docs/legal/`. `export:web` and `e2e` do it first |
| `node scripts/icons.mjs` | Redraws every icon from the one drawing in that script |

## Notes

- Packages are pinned to Expo SDK 58. Add one with the version Expo names for this SDK.
- `app.json` holds a placeholder bundle identifier (`app.paracosm.game`). The real one is
  chosen with the Apple account.
- The app has no licence of its own yet. What remains of Expo's template is covered by
  `THIRD-PARTY-NOTICES.md`.
