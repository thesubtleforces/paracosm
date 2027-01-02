# Paracosm privacy notice

> **Draft for the owner's approval.** Not legal advice. The tables below are the engine's
> data map: they have to stay true as the engine changes. What each claim about another
> company rests on, and when it was last checked, is in `docs/legal/README.md`.

## The short version

- Paracosm keeps what it needs to run your stories and to answer you, and nothing else.
- What you write is sent to AI companies so they can write the next scene. It is sent without
  your name or account id, and only to services that say they will not train on it.
- A scene to step into, if you ask for one, sends a description of your story's last place
  and a picture of it to two more companies, which have not made that promise. They are
  named below.
- Nothing is sold. There is no advertising profile and no third-party analytics.
- `/deletemydata` deletes your stories and your account.

## Who is responsible

{{seller}}, {{address}}. Contact: {{privacy_contact}}.

## What is kept, and why

| What | Why | Kept for |
| --- | --- | --- |
| Your Telegram user id and the display name you use there. In the app: a random id worked out from a secret that stays on your device, and nothing else about the device | To know which stories are yours | Until you delete your account |
| If you choose Sign in with Apple: the number Apple gives us to stand for you, which is different for every app. No name and no email are asked for | So that a new phone can find your account | Until you delete your account |
| In the app: a scrambled copy of your sign-in token (the token itself stays on your device), with when it was made and last used | So that you stay signed in | 30 days from when it was made, or until you sign out or delete your account |
| A code to join the app to your Telegram account, if you ask for one | To make the two one account | Ten minutes, or until it is used |
| What you type or tap to the game, and the scenes it writes back | To run the story and let you come back to it | Until you delete the story or your account |
| A clip of the act you tap in a scene at a story's last decision. Your browser records those seconds of the scene itself (its picture and its sound, and nothing of you or of where you are) and hands the file to the game | To send it to you in your own chat, to keep | Not kept by us: it is sent to your chat and we hold no copy. In your chat it is a message like any other, and Telegram's to keep |
| In the app: the picture a story of your own opens on, the picture a story ends on, and the pictures of a chronicle. On every platform: the portrait the game had drawn of your hero, and any face it had drawn, for your story alone, of someone your hero met | To show them to you again, and to keep your hero looking the same from one day to the next | Until you delete the story or your account. Every other picture, clip and voice note is deleted by the company that made it, a day after it was made |
| Your confirmation that you are 18 or over, and which version of the terms you accepted | We are required to ask | Until you delete your account |
| In the iPhone app, where the law has apps ask: if your phone says its holder is under 18, the fact that it said so. Nothing is kept if it says 18 or over, or if it is not asked | The game is for adults only | Two weeks, when the account is deleted |
| Purchases: what was bought, when, the payment platform's reference, and the platform account that paid. For purchases in the iPhone app that account is a name we make up for you, used for purchases and nothing else | To give you what you paid for, to refund you, and for tax records | Seven years |
| A count of your turns and what they cost us, under a random id | To enforce plan limits and understand our costs | Kept; cannot be tied back to you after deletion |
| Events such as "a story started" or "a story ended", under the same random id | To see where players get stuck | 13 months |
| Messages you send through `/feedback`, `/report` or `/support` | To answer you | 12 months after the last reply |
| Your passport: which stories you finished, which ending you reached, and one thing your hero kept from each | To show them to you and to carry the keepsake into your next story | Until you delete your account |
| A hero of your own, if you describe one: the sentence you wrote, the hero made from it, and on plans that draw faces a picture of their face (drawn from how the hero looks, never from their name or yours) | To let you play them in any story | Until you describe another, ask for them to be forgotten (`/hero forget`), or delete your account |
| The word that followed the link you first opened the game from (a friend's card, an invitation, or a label on one of our own posts) | To learn which links bring players | Until you delete your account |
| For each card you were given to pass on: a random code and which story it opens | So that the card works for whoever you send it to | The code is kept; your account is removed from it when you delete your account |
| For the Daily: which day's chapter you played and which ending you reached | To give you one go a day and to show everyone how the day went, as shares, never by name | Until you delete your account |
| Whether you asked for reminders, and when the last one was sent | To send them no more often than promised | Until you turn them off or delete your account |
| In the iPhone app, if you turn notifications on: the address your phone gives the app for them. It reaches this app on your phone and nothing else | To tell your phone that the maker has answered you, that a chronicle is ready, or that a story is waiting | Until you turn notifications off in the app, delete your account, or remove the app. An address the app has not confirmed for six months is deleted |
| Operational logs (errors, timings) | To keep the service running | 30 days |
| Your network address | To limit how fast one connection can send requests or make new accounts | Not kept: it is counted in memory and never written down |
| Encrypted backups of all of the above | To recover from a failure | 30 days |

In a group chat the game reads only messages addressed to it: commands, button taps and replies
to its own messages. It does not read, store or process the rest of the conversation.

## Who else sees it

| Company | What it receives | Why |
| --- | --- | --- |
| Telegram | Everything you send the bot, as with any Telegram bot | It is the chat platform |
| Anthropic (Claude models) | The text of the current scene and your action, with no name or account id | To write the next scene. Anthropic's terms for this service say it does not train its models on the text, and that it deletes it within 30 days. Text that its automated checks flag as breaking its usage rules can be kept longer |
| OpenRouter, and the model hosts it routes to | The same text, for stories that use other models | To write the next scene. OpenRouter says it does not store the text of requests. The game tells it to use only hosts that neither keep the text nor train on it. If one of these models is down, OpenAI or Microsoft Azure may write a scene in its place. They may keep the text for a time to look for abuse, but do not train on it |
| fal (pictures, clips and voice), when those features are on | One sentence describing the scene, the written look of the characters in it, the portrait it drew of your hero earlier (so that the hero looks the same), and, if you asked for scenes to be read aloud, the scene's words. Never your name, your account id or the name of a character | To make a picture, a short clip or a voice note. fal is told to keep no copy of the request, and to delete what it made after one day |
| Reactor, and Alibaba Cloud, whose model it runs for us (a scene to step into, and only if you ask for one) | One paragraph describing the last place of your story and how its hero looks, and one picture of that place. Where a scene is a story's last decision, the paragraph describes that moment (your hero, and the other people in it, each by how they look), and the picture is of the moment. Never your own name or your account id. The names of your story's people, your hero's included, are replaced by how each of them looks before anything is sent. While you are in the scene your browser is connected straight to Alibaba Cloud's video network, which sends the moving picture and is sent which way you walk and look and what you do there (for a decision: one sentence saying what your hero does, for the choice you tap). As with anything a browser connects to, it sees your internet address and what kind of browser and device you use, and its code in the page reports how the connection is doing. The page never asks for your camera or your microphone | To build the place and show it moving. Neither company says how long it keeps what it is sent, and Reactor says it may use what it is sent to improve its service. If you never tap "Step inside", nothing goes to either |
| Apple (iPhone app only) | What you buy, as with any App Store purchase. If you choose Sign in with Apple, that you used it with this app. If you turn notifications on, the same fixed line Expo is given, to deliver. If your phone is asked your age, Apple answers the app; we do not send Apple anything about you | To process purchases, to deliver notifications, and to let a new phone find your account |
| Expo (iPhone app only, and only if you turn notifications on) | The address your phone gave the app for notifications, and one of three fixed lines ("The maker has answered", "Your chronicle is ready", "A story is waiting"). Never your name, your account id, or any of a story's words | It passes the notification to Apple, which delivers it to your phone |
| RevenueCat (iPhone app only) | Apple's record of your purchases in this app, under a name we make up for it alone. That name is not your account id and is used for nothing else | It checks Apple's receipts for us and tells us what you hold. When you delete your account we ask it to delete what it holds |
| Cloudflare (the app and the website only) | Everything the app or the site sends and receives passes through it, encrypted on the way | It carries the connection between your device and our server |
| Our hosting provider | Encrypted data at rest | To run the service |

We do not send your Telegram id, your display name or your payment details to any AI company.
Character names you invent are part of the story text and are sent.

## What the app keeps on your device

A random secret that stands for this install, a sign-in token, the fact that you agreed to
the terms, where your phone was asked your age, whether it said 18 or over, and whether
the app has already asked you about notifications. On an iPhone they are in the keychain;
in a browser, in the browser's own storage for the site.
The app holds no story text, no advertising id and no analytics. Deleting your account
from the app removes all of them.

Pictures the app has shown you (the ones kept with a story, and the face of a hero of
your own) may stay in your phone's or browser's own cache, where only you can see them,
until that cache is cleared. Deleting a story, a hero or your account removes them from
our server at once; it cannot reach into that cache.

## Your choices

Each of these is a command in Telegram. In the app the same things are under Settings.

- **See your data:** `/me` shows what the game holds about you, and `/passport` the stories
  you have finished; ask through `/support` for a full copy.
- **Take a story with you:** `/saves`, then a story, then "Take a copy", sends you a text
  file of it: what happened turn by turn, how it stands, and every roll of the dice.
- **Delete one story:** `/saves`, then a story, then "Delete it". Its plan, its state, its
  journal, its rolls and the words of its turns are removed. The titles on a list the game
  showed you earlier stay in your chat history, as any message does.
- **Delete it:** `/deletemydata` deletes your account and stories, and stops any plan bought
  in Telegram from renewing. A plan bought in the iPhone app is not cancelled by deleting
  your account: only you can cancel it, in Settings on your iPhone, under your name,
  Subscriptions. Purchase records are kept as long as the law requires, with the platform
  account that paid, so that a payment can still be refunded. Cost counts remain under a
  random id that is removed from those records, so it can no longer be tied to you. Backups
  age out within 30 days.
- **Notifications (iPhone app):** the app asks once, after a story has ended, and never
  before. Settings, then Notifications, turns them off, and the address your phone gave is
  deleted at once. Reminders of a story left waiting are a separate choice, under You.
- **Object or ask a question:** {{privacy_contact}}.

If you live in the EU, the UK or California you have rights of access, correction, deletion
and portability, and the right to complain to your regulator. We rely on the contract with you
to run the game, and on legitimate interests for security and for understanding costs.

## Children

Paracosm is for adults. We do not knowingly keep data about anyone under 18. If we learn that
an account belongs to someone under 18, because they say so or because their phone does, it
stops at once, and the account and its stories are deleted two weeks later. The two weeks
are there for one reason: so that an adult who was misunderstood can say so, through
`/support`, before anything is lost.

## Security

Player data is encrypted at rest, with the key held apart from the data. Access is limited to
the maker. No system is perfectly safe; if something goes wrong that affects you, you will be
told.

## Changes

If this notice changes in a way that matters, the game will tell you before the change takes
effect.
