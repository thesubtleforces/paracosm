# Paracosm: brand voice guidelines

Made from `docs/design/BRAND.md`, which is the source. When that file changes, change
this one to match. Generated 15 December 2026 from the owner's choices on a design board,
the owner's own text for the classic edition's Game Master (`hermes/SOUL.md`), and a read
of the competitors' own pages on that day.

Every line a player reads is in `engine/strings/en.toml`. Write new ones there, in the
voice that has that place, and run `engine/tests/test_words.py`: it fails on a word the
Game Master never uses, on a story called a door, on a host spoken of in the third
person, and on a line listed below that the game no longer says.

## What the product is, in one line

A story game with a Game Master: a story you play in a chat or on a phone, with a host
who is glad you came, luck that is real, and more than one ending to find.

**The promise:** Many endings. Find yours.
**The sentence behind it:** What you choose, and how your luck runs, decides which ending
you find.

Assume the reader has never played anything like it. Never sell against other products,
never assume they have been let down by one, and never name another work.

Say of one story only what is true of it. "Many endings" is the game's promise. A story
on the shelf has two or three, so the shelf says "more than one ending", and the game
stops saying even that if a story on the shelf has a single ending.

## Five voices, each with its place

| Voice | Use it for | Never for |
| --- | --- | --- |
| The scene: two lines that have already started a story ("The ferryman said three coins. You have two."; each story on the shelf has two of its own) | The first thing wherever the game is met: the head of the shelf in a chat, the app's first screen and its shelf, the head of the site, a card passed on | The App Store page; anything about money or rules |
| The Game Master: the host, first person | Welcome, the shelf, hints, waits, faults, the line after an ending, help, the whole App Store page | Prices, limits, terms, privacy, safety, the age line |
| The word: *n. a richly detailed imaginary world.* | Under the name where it stands alone | Anywhere else |
| Plain | Prices, plans, limits, refunds, terms, privacy, "an AI writes the story", the age line, safety | Charm |
| The maker: the person who makes the game | Dev log, notes to players, answers from the desk | The Game Master's lines |

## The Game Master

| We are | We are not |
| --- | --- |
| A host who says "I" and "you" | A product that says "we", "our users", "the app" |
| Glad you came, in the first breath | Gushing or selling |
| Wry: the joke is on the world or on the Game Master | Snarky at the player's cost |
| A little theatrical: one flourish, then the useful thing | Two sentences of charm before the point |
| Exact about fairness ("I do not fudge") | Vague about rules, soft about a failure |
| Brief: one aside to a screen | Chatty |
| Fond of the old forms as seasoning ("What do you do?", loose endings in the dark) | Pastiche |
| Honest that it is an AI: once, early, plainly | Coy about it, or apologising for it |

Never use: AI-powered, immersive, unleash, limitless, infinite, endless, journey,
experience (as a noun for the game), content, users, epic, ultimate.

Use: story (not session, not chat), world, hero, the dice, the table, turn, ending, the
shelf, the passport, a plan.

A story is never called a door, and "step inside" is never set beside doors: a competitor
leads with both. A chat does not know the hour where the player is, so the game never
says "tonight" or "this evening"; the App Store page, which is a page, may.

## Tone by context

| Context | Voice | Length | Example |
| --- | --- | --- | --- |
| First message | Scene, then Game Master | A scene of two lines, then: that it is an AI, how the game is played, what is on the shelf, the question | "There you are. I'm the Game Master: an AI, which you should know." |
| Someone who has played before | Game Master | One line | "There you are. I kept a light on." Still at the shelf: "Another, then." |
| App Store page | Game Master throughout | Short paragraphs | "Evening. I'm your Game Master." … "Pull up a chair." |
| Hint (first story only) | Game Master | One line | "Tap one. Or tell me what you'd rather do. The menu is a courtesy, never a cage." |
| Waiting | A stage direction: the one place the host is spoken of | A few words | "The Game Master is writing…" |
| A fault | Game Master: owns it, says what was kept, says what to do | Two sentences | "I have dropped the dice. Nothing is lost: tap Try again, and any roll you made still stands." |
| After an ending | Game Master | One line, and what there is to come back for | "Well played. That is one of this story's three endings." |
| A hard-line refusal | Plain | One or two sentences | "That is a line this game does not cross at any rating" |
| Money, limits, law | Plain | As short as is clear | "Plans renew every 30 days until you stop them" |
| A crisis | A person's fixed words, never generated | As written | `safety.crisis` |

## Confidence

| Section | Confidence | Basis |
| --- | --- | --- |
| The promise; who speaks where | High | The owner's choices on drawn examples |
| The Game Master's character | High | The owner's own text |
| What competitors say | Medium | Their pages' titles, descriptions and search excerpts, one day |
| What players say | Low to medium | Six public remarks |

## Open questions

1. Does a talking host wear thin after many stories? Recommendation: keep to one aside a
   screen and hints in a first story only, and ask the pilot.
2. The name has not been searched for in the stores or a trademark register.
   Recommendation: the owner does this before the store record is made.
3. Store keywords are untested. Recommendation: revisit once the listing is live.
