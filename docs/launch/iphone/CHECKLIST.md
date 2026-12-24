# The checklist for your own iPhone

Everything else about the app was tested on this side: its screens with the phone stood
in, its pages in a real browser, and the game behind it under load. This list is the part
only a real phone can show. None of it has been seen on a phone yet.

Do it once on the first build, and again on the build you send to Apple. It takes about
an hour, most of it playing a story. When every line holds:

```sh
paracosm gates say device_list yes
```

If a line does not hold, write down what you saw instead, run `paracosm report` on the
server, and paste both to whoever maintains the game. Carry on down the list: one line
failing rarely stops the others.

## 1. Getting in

| Do | You should see |
| --- | --- |
| Install the build from TestFlight and open it | "Paracosm", what the game is, and "Have an invitation?" Nothing about any other place to play |
| On the server: `paracosm invite new --note me`. Paste the code into the app, tap "Use this invitation" | The first screen: an AI writes the story; the names of the AI services; "I agree, and I am 18 or over" |
| Tap "Read the terms", then come back | The terms, readable, and a way back |
| Tap "I agree, and I am 18 or over" | Home: "Continue" if there is a story, the eight worlds, the Daily, "Describe your own" |
| Close the app completely and open it again | Home again. You are not asked to agree twice |

## 2. A story, start to end

| Do | You should see |
| --- | --- |
| Tap a world | "Who will you be?": the story's people, each with a face, and the first of them chosen |
| Tap "Describe someone of your own", write a sentence, tap the button under it | On a new install the button reads "Make them (I am 18 or over)", and after that "Make them". The keyboard does not cover the box or the button. In a second or two someone new stands last, marked "Yours", and is the one chosen. On your pilot plan their face arrives in their arch a few seconds after that (a free player's stays the plain arch). Not yet seen on a phone: tell me if the box hides under the keyboard, or if the face never comes |
| Start the world | A picture, a scene of a few sentences, the goal at the top, and choices. Within a few seconds |
| Tap a choice | "Rolling", then the next scene. The goal stays at the top |
| Type an action of your own and send it | The keyboard does not cover what you are typing. A scene that answers what you wrote |
| Make a move that needs a roll | The difficulty, the die and what it changed. **The phone taps your hand as the die lands** |
| Play on to the ending (about ten minutes) | An ending, an epilogue, the numbers of your story, and a card to pass on |
| Open Passport | The story you finished, the ending you reached, and what your hero kept |
| Open Table during a story | Your hero, your inventory and the quest log. And the story's map: one picture, dark, with a pool of light and a name at each place the story has been, and a ring round where it is now. If the whole map is dark, or none of it is, say so: how the dark is drawn has only been seen in a browser |

## 3. When things go wrong

| Do | You should see |
| --- | --- |
| Send a move, and at once close the app completely. Open it again | The same turn, finished. It was not played twice, and nothing was lost |
| Turn on Airplane Mode and tap a choice | Words saying the game cannot be reached, and a way to try again. No blank screen |
| Turn Airplane Mode off and try again | The story carries on from where it was |
| Leave the app in the background for an hour, then come back | The story as you left it, and anything the game said meanwhile |

## 4. The look of it

| Do | You should see |
| --- | --- |
| Look at the top and bottom of every screen | Nothing hidden under the camera cut-out or the bar at the bottom |
| Turn the phone on its side | The app stays upright |
| Settings (the phone's), Display, Text Size: the largest. Open a story | Text larger, nothing cut off, the choices still tappable |
| Turn on VoiceOver and swipe through a scene | The scene is read, then each choice, each as a button |
| Switch the phone between light and dark | The app readable in both |

## 5. Your account

| Do | You should see |
| --- | --- |
| More, Settings, You: Sign in with Apple | Apple's own sheet. It asks for no name and no email. Then words saying this phone is signed in |
| Delete the app, install it again from TestFlight, open it | Your account and your stories, without an invitation: the phone's keychain normally keeps the install's secret through a reinstall. If it asks for an invitation instead, make another on the server, and then More, Settings, Sign in with Apple finds your account |
| Under a scene, tap "Report this scene" and send it | Thanks, in the app. On the server, `paracosm desk` shows the report with the scene attached |
| On the server, answer it: `paracosm desk reply <its id> Thank you` | The answer appears in the app, in your story, signed as the maker |

## 6. Notifications

First on the server, once: `paracosm switch app_notifications on`.

| Do | You should see |
| --- | --- |
| Open the app for the first time | **No** request to send notifications |
| Finish a story | Now a card asks, once, and says what you will be told. Say yes. The phone's own question follows |
| Lock the phone. On the server, answer a note of yours from the desk | A notification: "The maker has answered." Nothing of the story in it |
| Tap it | The app opens at your story, with the answer there |
| More, Settings, Notifications: turn them off. Answer another note | No notification. The answer is still in the app |

## 7. Buying, in Apple's test store

This needs the products made at Apple (`PRODUCTS.md`) and `paracosm purchases on` done.
Then on the server: `paracosm switch apple_payments on`. Nothing here costs money:
TestFlight purchases are Apple's test purchases.

| Do | You should see |
| --- | --- |
| More, Plans | Resident and Worldbuilder, what each gives, and each one's price **from the store**. The sentence about renewing, "Restore purchases", and links to the terms and privacy |
| Subscribe to Resident | Apple's sheet, marked as a test. Then the app says you are a Resident. On the server, `paracosm plans` lists it, booked as worth nothing |
| Play past an ending: "Continue this story" | It continues |
| Subscribe to Worldbuilder | The app says Worldbuilder, at once |
| Wait for the test plan to renew (Apple's test months are minutes or a day long) | Still a Worldbuilder. `paracosm purchases` says a notice was heard |
| In the phone's Settings, your name, Subscriptions (or the App Store's sandbox account page): cancel it | After the test period ends, the app says the plan has ended, and what you played is still there |
| Delete the app, install it again, More, Plans, "Restore purchases" | The plan you hold, if one is still running |

When a plan bought here showed in the game, renewed, and ended when you cancelled:

```sh
paracosm gates say sandbox_purchase yes
```

## 8. Pictures and sound, if they are on

`paracosm media` on the server says whether they are.

| Do | You should see |
| --- | --- |
| Start a story | Its opening picture. The next day, the same picture is still there |
| Ask for a scene to be read aloud (on a plan that has voice) | A voice note that plays, with the phone's silent switch on too |
| Reach a chapter's end on Worldbuilder | A short clip that plays in the story |

## What this list cannot show

- **A real charge.** Purchases cannot be made for real until Apple has released the app.
  The first real purchase, and its refund, are a check for the first day
  (`IPHONE.md`, "The first day").
- **The age signal.** A phone answers only where a law has apps ask, and only for an
  account in that place. The app's handling of each answer is tested with the phone stood
  in (`app/tests/account.test.tsx`).
