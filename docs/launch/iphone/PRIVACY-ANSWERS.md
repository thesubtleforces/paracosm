# The privacy answers: what Apple shows on the app's page

> **Draft for the owner's approval.** Apple asks these in App Store Connect (your app,
> App Privacy) and turns the answers into the "App Privacy" box on the store page. They
> are the privacy notice (`docs/legal/privacy.md`) put into Apple's own categories, as
> Apple defined them on 13 December 2026. If the notice changes, these change with it.

Apple counts something as "collected" when it leaves the device and is kept for longer
than it takes to answer the request. It counts what the app's own parts do as the app's
doing: here that is the purchase provider's code and the notification service.

## First question

**Do you or your third-party partners collect data from this app?** Yes.

## What is collected

For each line: tick the data type, then give the purpose, whether it is linked to the
person, and whether it is used to track them.

| Apple's data type | What it is here | Purpose | Linked to the person | Used for tracking |
| --- | --- | --- | --- | --- |
| Identifiers: **User ID** | A random id for this install; the number Apple gives if they use Sign in with Apple; a made-up name used only for purchases | App Functionality | Yes | No |
| Identifiers: **Device ID** | Only if they turn notifications on: the address their phone gives the app for them | App Functionality | Yes | No |
| User Content: **Gameplay Content** | What they type or tap, the scenes written back, their saved stories and their passport | App Functionality | Yes | No |
| User Content: **Customer Support** | Notes, reports of a scene, and questions they send the maker | App Functionality | Yes | No |
| Purchases: **Purchase History** | What was bought, and when | App Functionality | Yes | No |
| Usage Data: **Product Interaction** | Events such as "a story started" and "a story ended", and a count of turns | Analytics, App Functionality | Yes | No |
| Diagnostics: **Other Diagnostic Data** | The server's own log of errors and timings | App Functionality | Yes | No |
| Other Data: **Other Data Types** | That they confirmed they are 18 or over, and which version of the terms they accepted | App Functionality | Yes | No |

"Linked: Yes" is the careful answer throughout. Events, costs and logs are kept under a
random id and not under a name, but while the account exists that id is the account's,
so Apple's definition counts it as linked.

## What is not collected (leave these unticked)

| Apple's data type | Why not |
| --- | --- |
| Contact Info (name, email, phone, address) | None is asked for. Sign in with Apple is asked for no name and no email |
| Health and Fitness | |
| Financial Info | Payment is Apple's. The game never sees a card |
| Location (precise or coarse) | A network address is counted in memory to slow abuse, and never written down |
| Sensitive Info | |
| Contacts | |
| Photos or Videos, Audio Data | The app records nothing and reads no photos. The microphone is never used |
| Emails or Text Messages | Players cannot write to one another |
| Browsing History, Search History | |
| Crash Data, Performance Data | The app carries no crash reporter and no analytics kit |
| Advertising Data | There is no advertising |
| Surroundings, Body | |

## Tracking

**Is data from this app used to track people?** No. Nothing is shared with a data broker
or an advertiser, and nothing is joined with data from other companies' apps. The app
never shows Apple's tracking prompt because there is nothing to ask permission for.

## The two links

| Field | Value |
| --- | --- |
| Privacy Policy URL | `<your address>/privacy` |
| Privacy Choices URL (optional) | `<your address>/privacy` |

## One thing Apple checks beside this

Apple has an app say where a person's words are sent, and ask first, when they go to an
outside AI (guideline 5.1.2(i)). The app's first screen does that before any story
begins: it names the companies, says that no name or account goes with the words, and
asks for one tap. Nothing of the player's is sent anywhere before that tap; a test holds
that (`app/tests/session.test.tsx`).
