#!/usr/bin/env node
/**
 * What the iPhone build will declare to Apple, checked on any machine: no account and no
 * Mac. It asks the app's own tool what the build's settings come to, and holds each line
 * that matters against what it must be. `ios.sh --check` runs this; so can you:
 *
 *   node scripts/ios-check.mjs
 *
 * It changes nothing, and it sends nothing anywhere.
 */

import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = join(dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(import.meta.url);
const plist = require('@expo/plist').default;
/** The id the repository ships with. It is nobody's until its owner says it is theirs. */
const PLACEHOLDER = 'app.paracosm.game';

let wrong = 0;
function hold(good, words, detail = '') {
  console.log(`  ${good ? 'ok ' : 'NOT'} ${words}${detail ? `: ${detail}` : ''}`);
  if (!good) wrong += 1;
}

function ask(args) {
  return execFileSync('npx', args, {
    cwd: here,
    encoding: 'utf8',
    env: { ...process.env, EXPO_NO_TELEMETRY: '1', CI: '1' },
    stdio: ['ignore', 'pipe', 'ignore'],
    maxBuffer: 64 * 1024 * 1024,
  });
}

/** Every privacy manifest a package ships, looking no deeper than a package keeps them. */
function manifestsIn(folder, depth = 0) {
  if (depth > 6 || !existsSync(folder)) return [];
  const found = [];
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === 'android') continue;
    const path = join(folder, entry.name);
    if (entry.isDirectory()) found.push(...manifestsIn(path, depth + 1));
    else if (entry.name === 'PrivacyInfo.xcprivacy') found.push(path);
  }
  return found;
}

// -- what the build's settings come to ---------------------------------------------------------

const config = JSON.parse(ask(['expo', 'config', '--type', 'introspect', '--json']));
const ios = config._internal.modResults.ios;
const info = ios.infoPlist;
const rights = ios.entitlements ?? {};
const id = config.ios?.bundleIdentifier ?? '';

console.log("What the iPhone build declares to Apple:");
hold(rights['com.apple.developer.applesignin'] !== undefined, 'Sign in with Apple');
// `ios.sh --no-age-signal` builds an app that asks nobody's age, for when Apple has not yet
// been told the app may: then the entitlement must be gone, and not merely unused.
const noAge = process.env.PARACOSM_NO_AGE_SIGNAL === '1';
if (noAge) {
  hold(rights['com.apple.developer.declared-age-range'] === undefined, "asks nobody's age, as it was told to be built");
} else {
  hold(rights['com.apple.developer.declared-age-range'] === true, "the phone's age signal may be asked");
}
hold(rights['aps-environment'] !== undefined, 'notifications');
hold((info.UIBackgroundModes ?? []).length === 0, 'nothing runs in the background', (info.UIBackgroundModes ?? []).join(', '));
hold(info.ITSAppUsesNonExemptEncryption === false, "encryption: only the phone's own https");
hold(info.NSAppTransportSecurity?.NSAllowsArbitraryLoads === false, 'https only');
hold(/never records/.test(info.NSMicrophoneUsageDescription ?? ''), 'the microphone sentence says the app never records');
hold(config.ios?.supportsTablet === false, 'an iPhone app, not an iPad one');

// -- the privacy manifest: every reason a linked package gives is declared ----------------------

const linked = JSON.parse(ask(['expo-modules-autolinking', 'resolve', '--platform', 'apple', '--json']));
const folders = new Set([join(here, 'node_modules', 'react-native')]);
for (const module of linked.modules ?? linked) {
  for (const pod of module.pods ?? []) folders.add(pod.podspecDir);
}
const own = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8'));
for (const name of Object.keys(own.dependencies)) {
  if (name.startsWith('react-native-')) folders.add(join(here, 'node_modules', name));
}
const needed = new Map();
let tracks = false;
for (const folder of folders) {
  for (const file of manifestsIn(folder)) {
    const manifest = plist.parse(readFileSync(file, 'utf8'));
    tracks = tracks || manifest.NSPrivacyTracking === true;
    for (const use of manifest.NSPrivacyAccessedAPITypes ?? []) {
      const reasons = needed.get(use.NSPrivacyAccessedAPIType) ?? new Set();
      for (const reason of use.NSPrivacyAccessedAPITypeReasons ?? []) reasons.add(reason);
      needed.set(use.NSPrivacyAccessedAPIType, reasons);
    }
  }
}
const declared = new Map(
  (config.ios?.privacyManifests?.NSPrivacyAccessedAPITypes ?? []).map((use) => [
    use.NSPrivacyAccessedAPIType,
    new Set(use.NSPrivacyAccessedAPITypeReasons ?? []),
  ]),
);
const missing = [];
for (const [kind, reasons] of needed) {
  for (const reason of reasons) {
    if (!declared.get(kind)?.has(reason)) missing.push(`${kind.replace('NSPrivacyAccessedAPICategory', '')} ${reason}`);
  }
}
hold(missing.length === 0, 'the privacy manifest gives every reason its packages give', missing.join(', '));
hold(config.ios?.privacyManifests?.NSPrivacyTracking === false && !tracks, 'no tracking');

// -- the build file ----------------------------------------------------------------------------

const build = JSON.parse(readFileSync(join(here, 'eas.json'), 'utf8'));
const address = build.build?.production?.env?.EXPO_PUBLIC_API_URL ?? '';
hold(build.cli?.appVersionSource === 'remote' && build.build?.production?.autoIncrement === true,
  'each build gets the next build number by itself');
hold(address === '' || /^https:\/\/[^/\s]+$/.test(address), "the game's address is https, or not set yet", address);

// -- what is sent to be built -------------------------------------------------------------------
// The build service is sent the app's folder, less what .gitignore names. A file called
// .easignore would be read in its place, and what .gitignore keeps back would then be sent.

const keptBack = new Set(readFileSync(join(here, '.gitignore'), 'utf8').split('\n').map((line) => line.trim()));
const mustKeepBack = ['node_modules/', '.expo/', 'dist/', '/ios', '/android', '.env', '.env.*',
  '*.p8', '*.p12', '*.key', '*.pem', '*.jks', '*.mobileprovision'];
const wouldBeSent = mustKeepBack.filter((pattern) => !keptBack.has(pattern));
if (existsSync(join(here, '.easignore'))) wouldBeSent.push('.easignore is there, and replaces .gitignore');
hold(wouldBeSent.length === 0, 'what is sent to be built leaves out the packages, anything built and any key',
  wouldBeSent.join(', '));

// -- what the iPhone build must not carry ---------------------------------------------------------
// A scene is shown by the video vendors' own code, which is a browser's (megabytes of it).
// Two files may import it, one for each kind of scene, and both names end in .web.ts,
// which the bundler leaves out of an iPhone build: there the app opens the scene in the
// browser instead.

// Any import of it, however it is written: the first vendor's kit, the world model's kit,
// and the live-video code that kit brings with it.
const VENDOR = /['"](@reactor-team\/|@reactor-models\/|@happy-oyster\/|aliyun-rtc-sdk)/;
const BROWSER_ONLY = [join('src', 'lib', 'oyster.web.ts'), join('src', 'lib', 'projector.web.ts')];
function sourcesIn(folder) {
  const found = [];
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) found.push(...sourcesIn(path));
    else if (/\.(ts|tsx|js|jsx|mjs)$/.test(entry.name)) found.push(path);
  }
  return found;
}
const importers = sourcesIn(join(here, 'src'))
  .filter((file) => VENDOR.test(readFileSync(file, 'utf8')))
  .map((file) => relative(here, file));
hold(importers.sort().join(',') === BROWSER_ONLY.join(','),
  "the video vendors' code is the browser's alone",
  importers.filter((file) => !BROWSER_ONLY.includes(file)).join(', ') || `found in: ${importers.join(', ') || 'no file'}`);
hold(['projector.ts', 'oyster.ts'].every((name) => existsSync(join(here, 'src', 'lib', name)) &&
  !VENDOR.test(readFileSync(join(here, 'src', 'lib', name), 'utf8'))),
  'on the phone a scene opens in the browser');

console.log('');
if (id === PLACEHOLDER) {
  console.log(`  note: the app's id at Apple is still the placeholder (${PLACEHOLDER}). ios.sh asks for yours.`);
}
if (address === '') {
  console.log("  note: no game address is built in yet. ios.sh takes it: ios.sh https://your.address");
}
if (noAge) {
  console.log("  note: this build does not ask the phone its holder's age. Where the law has apps ask,");
  console.log('        the App Store build must: docs/launch/IPHONE.md, "The age signal".');
}
if (wrong) {
  console.log(`\n${wrong} of these are not as they must be. Nothing was built.`);
  process.exit(1);
}
console.log('All of it is as it must be.');
