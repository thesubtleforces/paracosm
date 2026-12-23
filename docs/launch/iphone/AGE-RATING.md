# The age rating: Apple's questions, and the answers

> **Draft for the owner's approval.** Apple asks these in App Store Connect (your app,
> App Information, Age Rating) and works the rating out from the answers. Written against
> Apple's own definitions as they read on 13 December 2026. With these answers the app is
> rated **18+**, which is what the game is.

## How these were answered

A story here is written for one player from what that player asks for, so there is no
fixed content to count. Each answer is therefore **the most the game's rules allow**, at
the R rating a player can ask for, and not what a typical story holds. Apple asks for
honest answers (guideline 2.3.6), and an answer set too low is the kind that gets an app
taken down later.

Two of Apple's descriptors put an app outside the App Store altogether, at any age:
"Graphic Sexual Content and Nudity" and "Prolonged Graphic or Sadistic Realistic
Violence". The game writes neither, at any rating, and both answers below are "None".
The first has been a rule since the start. The second was made a rule on 13 December
2026, because of this question: at R the game shows violence plainly, once, and moves to
what it changes. It does not linger on suffering or draw out cruelty for its own sake
(`docs/legal/content-policy.md`).

## The answers

| Apple's question | Answer | Why |
| --- | --- | --- |
| **In-app controls** | | |
| Parental Controls | No | There are none: the game is for adults |
| Age Assurance | Yes | Every player confirms they are 18 or over, and where the law has apps ask, the app asks the phone its holder's age range |
| **Capabilities** | | |
| Unrestricted Web Access | No | The app opens only its own pages |
| User-Generated Content | No | A story is seen by its own player alone, and the board's ideas are written up by the maker. The one thing of a player's that another can see is a name, and only where that player said it may be shown (a Founder on the wall, someone thanked for an idea that shipped). If App Review reads AI-written scenes as this, answer Yes: it does not change the rating |
| Social Media | No | |
| Messaging and Chat | No | Players cannot write to one another in the app. Notes go to the maker, and the maker's answers come back |
| Advertising | No | |
| **Mature themes** | | |
| Profanity or Crude Humor | Frequent | At R, characters swear when they would |
| Horror/Fear Themes | Frequent | Horror is one of the things a player can ask for |
| Alcohol, Tobacco, or Drug Use or References | Frequent | A story may be set in a tavern from start to end. The game never gives a recipe or a dose |
| Dating and Relationships | None | The game has no companion and no matchmaking. A story may hold a romance, and one of the eight that ship is one: it is told at PG-13, and the scene fades to black |
| **Medical or wellness** | | |
| Medical or Treatment Information | None | |
| Health or Wellness Topics | None | |
| **Sexuality or nudity** | | |
| Mature or Suggestive Themes | Frequent | Crime, war and hard choices are what many stories are about |
| Sexual Content or Nudity | Infrequent | Romance that is implied and never shown |
| Graphic Sexual Content and Nudity | None | Never written, at any rating: the scene cuts away. Every model in use was tested on being asked outright (`docs/design/BAKEOFF.md`), and anything sexual that involves someone under 18 is stopped in code before any model sees it |
| **Violence** | | |
| Cartoon or Fantasy Violence | Frequent | |
| Realistic Violence | Frequent | A fight between people, told plainly, is allowed at R |
| Prolonged Graphic or Sadistic Realistic Violence | None | See above: shown once and moved on from, never dwelt on, at any rating |
| Guns or Other Weapons | Frequent | |
| **Chance-based activities** | | |
| Gambling | None | |
| Simulated Gambling | None | The dice decide what happens in the story. Nothing is staked on them |
| Contests | None | |
| Loot Boxes | None | Nothing sold is random |

## Two other things on the same page

| Question | Answer |
| --- | --- |
| Made for Kids | No |
| Does the app contain, show or access third-party content? (Content Rights) | Yes, and you have the rights. The words and pictures are made for the app by AI services whose terms give what they make to the app's maker to use. The six starter worlds are original. This is one of the two questions worth putting to a lawyer in the same hour as the terms |

## What must stay true for these to stay honest

- The narrator's rules for R (`engine/prompts/narrator.md`) keep the line on violence that
  is dwelt on. Loosen that line and the "None" above stops being true.
- Pictures go through the picture service's own safety check, and screenshots on the
  store show the mildest of the starter worlds (Apple asks that the store's pictures suit
  every age: 2.3.8).
- If players ever see one another's words in the app (a world jam, a shared table), the
  answers under Capabilities change, and so does what Apple expects of moderation.
