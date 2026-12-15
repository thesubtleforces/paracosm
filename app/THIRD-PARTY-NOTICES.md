# Third-party notices

This app has no licence of its own yet: that is the owner's decision, and until it is
made, nothing here grants anyone the right to copy or reuse the app.

The project was started from Expo's default template (`create-expo-app`), and a few
lines of its configuration remain (`tsconfig.json`, `.gitignore`, the outline of
`app.json` and `package.json`). That template is distributed under the licence below,
which applies to those remains and to nothing else in this folder.

The packages the app depends on are listed in `package.json`, and each carries its own
licence inside `node_modules/` once installed.

## The typefaces, in the app and in the built pages

Three typefaces, each under the SIL Open Font License 1.1. The licence asks that its text
and each face's copyright notice go wherever the font does, so both are in
`public/fonts-licence.txt`, which is built into the site as `/fonts-licence.txt`.

| Face | What it is for | How it is carried |
| --- | --- | --- |
| Newsreader, by Production Type | What the Game Master tells: scenes, and what it says outside one | Three files (regular, italic, medium), from `@expo-google-fonts/newsreader` |
| Instrument Sans, by Rodrigo Fuenzalida and Jordan Egstad | Everything tapped or read at a glance | Three files (regular, medium, semibold), from `@expo-google-fonts/instrument-sans` |
| Bricolage Grotesque, by Mathieu Triay | The name, PARACOSM, and nothing else | No file: the outlines of those eight letters (`src/components/wordmark-path.ts`), drawn from the face at width 78 and weight 700 |

The drawings (the mark, the lantern, the icons) are the app's own. `react-native-svg`,
which draws them, is MIT.

## The video vendors' code, in the built pages

The pages in `../site` are built from this app and committed, so that a server running
the game needs no build tools. Two of their files hold other companies' code, and only
the page that shows a scene asks for them:

| Built file | Whose code | Its licence, as its package states it |
| --- | --- | --- |
| `walk-…js` | The app's scene page, with `@reactor-team/js-sdk` and `@reactor-models/happy-oyster` | Apache-2.0, and MIT |
| `reactor_wasm-…js`, `hls-…js`, `mp4box-…js` | `@reactor-team/js-sdk` and what it brings (`hls.js`, `mp4box`, `awaitqueue`) | Apache-2.0; `mp4box` is BSD-3-Clause and `awaitqueue` is ISC |
| `lib-…js` | The live-video half of `@reactor-models/happy-oyster`: Alibaba Cloud's `aliyun-rtc-sdk` 7.3.3, with `crypto-js` | `aliyun-rtc-sdk` **states no licence** in its package; `crypto-js` is MIT |

Two things the owner should know about `aliyun-rtc-sdk`, read on 15 December 2026:

- **It states no licence.** It is Alibaba Cloud's own kit for its video network, published
  on npm for building it into applications, which is how it is used here. Committing the
  built pages to a public repository also publishes that file. If that matters to the
  seller, the fix is to stop committing `site/` and build it at install, or to ask
  Alibaba Cloud.
- **It carries its own copy of an old HTTP library** (axios 0.21), inside its file, with
  published security advisories. It cannot be replaced from here: an override in
  `package.json` changes the copy npm installs, which the build does not use. Nearly all
  of the advisories concern a server (proxies, redirects, uploads) or need another fault
  in the same page to be of use. The file is fetched only when a real scene is opened.
  `npm audit` lists it, with `uuid`, as three "high" and one "moderate" finding that the
  app had not before.

Like all code on a page, the vendors' code runs with the page's own reach: on the
scene's page it could read what the site keeps in that browser, a sign-in token
included, if a player also uses the app in the same browser. It is the code that was
pinned and built here, not code fetched from a vendor when the page opens.

---

The MIT License (MIT)

Copyright (c) 2015-present 650 Industries, Inc. (aka Expo)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
