# Notes for App Review

> **Draft for the owner's approval.** Apple reads these when it reviews the app. They go
> in App Store Connect, on the version's page, under "App Review Information". Apple asks
> that they be specific (guideline 2.3.1), so each line says where in the app a thing is.
> Written against the guidelines as they read on 13 December 2026.

## The fields above the notes

| Field | Value |
| --- | --- |
| Sign-in required | No. The app needs no account |
| Contact: first name, last name, phone, email | Yours. Apple writes or calls if something stops the review |
| Attachment | None is needed |

## The notes: paste this, with your address in place of `<your address>`

```text
Paracosm is a text adventure. An AI writes each scene for one player, who taps a choice or types what their character does. Dice are rolled by the app's server and shown.

GETTING IN
No account and no sign-in. Open the app, read the first screen, tap "I agree, and I am 18 or over", and choose a story on Home. A first story takes about ten minutes and reaches a real ending.

WHERE THINGS ARE
- AI disclosure and permission (5.1.2(i)): the first screen, before anything is sent anywhere. It names the AI services, says what is sent to them and what is not, and asks for one tap.
- Reporting content (1.2): "Report this scene", under every scene. A report reaches the developer, who answers inside the app (More, then Community).
- Filtering (1.2): requests the game never plays are stopped before a scene is written, and the story says so in a sentence and carries on. The limits are listed at Settings, "What stories may hold".
- Blocking (1.2): players cannot see or write to one another in the app, so there is nobody to block. An account that keeps pushing past the limits is restricted by the service and the developer is told.
- Contact (1.2): Settings, "Help and contact".
- Deleting an account (5.1.1(v)): Settings, "Delete my account and everything in it". It deletes the account on the server and clears the phone.
- Sign in with Apple is optional (Settings). It lets a new phone find an existing account. No name and no email are asked for.
- Notifications are optional. The app asks once, after a story has ended, never at first launch.

AGE
The app is for adults. The first tap confirms 18 or over. Where the law requires apps to ask, the app asks the device for its declared age range (Declared Age Range API) and stops the account if the answer is under 18.

PURCHASES
Two auto-renewing monthly subscriptions in one group, Resident and Worldbuilder. They are at More, then Plans, with what each gives, its price and length, the renewal terms, "Restore purchases", "Change or cancel in the App Store", and links to the terms and the privacy notice. The free game is complete without them: a free story is a whole short story with an ending, and a plan continues a story past it.
The same game also runs inside a messaging app, with that platform's own purchases. A plan bought there is honoured here, as 3.1.3(b) allows, and every plan is also sold here as an in-app purchase. The app never points to another way to pay.

THE MICROPHONE SENTENCE
The app never records and never asks for the microphone. One of its libraries, used only to play voice notes, contains recording code, so the build carries a microphone usage sentence. The sentence says the app never records.

CONTENT
Stories are PG-13 unless a player asks for R. At R, language is stronger and violence is shown plainly and briefly, never prolonged or sadistic. No story includes explicit sexual content. The rules are at <your address>/content.

The server is running at <your address>.
```

## Three lines that depend on how things stand when you submit

- **If the app is still closed to new installs** (you have not yet run
  `paracosm switch app_devices on`), the reviewer must be handed a way in, or they will
  meet a page that says the app is opening by invitation. Make one invitation that many
  devices can use, and put it in the notes under GETTING IN:

  ```sh
  paracosm invite new --uses 50 --note "App Review"
  ```

  ```text
  The app is opening by invitation for now. On the first screen, paste this invitation and tap "Use this invitation": inv-...
  ```

  At the launch itself the app is open, and this line comes out.
- **If the chronicle is on sale**, add under PURCHASES:
  `A consumable, "Illustrated chronicle", is offered under the ending of a finished story.`
- **If you built with `--no-age-signal`**, take out the second sentence under AGE. Before
  the App Store, the build should ask (see `IPHONE.md`, "The age signal").

## What must be true on the day, or the review fails

| | Why |
| --- | --- |
| The game is running at its address, and stays up while Apple reviews | "Turn on your back-end service" is Apple's own reminder (2.1). A reviewer who meets "The game cannot be reached" sends the app back |
| Apple's test purchases count: `paracosm set apple.accept_sandbox` is not `false` | Apple's reviewers buy in the sandbox, on the build that goes on sale. A purchase that gives nothing is a rejection. `paracosm gates launch` checks this |
| Plans are on sale: `paracosm switch apple_payments on` | What the listing says is sold must be findable in the app (2.1(b)) |
| The products are attached to the version | The first time, products are reviewed with the app (see `PRODUCTS.md`) |
| The free-play budget has room, and free play is not paused | The reviewer is a free player. `paracosm budget` |

## If Apple writes back

Apple's messages arrive in App Store Connect, under the version, and by email. They quote
the guideline. Paste the message to whoever maintains the game before you change
anything: most are answered by pointing at a line above, and a reply in the same thread
is usually enough.
