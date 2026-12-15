# The first fifty players

Where they come from, in what order, what to say, and how to tell which place worked.

Nothing here is posted by the game or by anyone but you. Every draft below is a starting
point in plain words, for you to rewrite in your own voice. The first post of each kind
is yours to approve, and so is every one after it.

## What to expect

Fifty players is three different groups, reached in three different ways.

| Who | How many | When | How they get in |
| --- | --- | --- | --- |
| The pilot: people who already play with you | 5 to 15 | Now, with the doors closed | An invitation each: `/invite` in your chat with the bot makes one |
| The cold test: strangers from the audience the game is for | 10 | After the pilot's gates hold | One invitation each, and nobody helping them |
| The quiet opening: anyone on Telegram | The rest | After the cold test's gates hold | The doors open: `paracosm doors open` |

A realistic first quarter on Telegram is 50 to 200 new players a month. The outward push
(the stores, the comparison lists, a launch post) waits for the iPhone app. Until then
the aim is not reach. It is to learn whether strangers finish a story, come back, and
bring someone.

`paracosm gates` shows which step you are on and what stands between you and the next.

## One rule for everything you post

Nothing public names, shows or leans on anyone else's film, show, book or game. Not in a
post, a screenshot, a hashtag or a reply. What the game offers can be said without it:

> Describe any world you can imagine, your own idea or one in the spirit of something
> you love, and play it as a fair, finished story.

Screenshots and clips come from the starter worlds or from your own original stories.
Check a screenshot of a player's story twice: their world may name something that is
not yours to show. Ask them first, in any case.

## The loop that is already built

Before any post, the game spreads itself in three ways. They cost nothing and need
nothing from you except players who finish.

| What | How it brings someone |
| --- | --- |
| The card after every ending | It carries a start code. A friend who taps it begins their own story in one tap |
| A table in a group chat | A free player can host one short table a week. Every guest is a new player who is already playing |
| The Daily | Everyone plays the same five-minute chapter, then sees how everyone else's ended. The card has a "send to a friend" button that opens today's chapter |

So the first job is not posting. It is getting the first ten people to an ending.
`paracosm stats` shows cards made and cards opened.

## A link for each place

Make one labelled link for each place you post, before you post there:

```sh
paracosm link solo-rpg-forum      # prints a start link that remembers where it was posted
paracosm link                     # every label, and how many players each has brought
paracosm stats --days 28          # "Where new players came from": started, finished, paid
```

A label is up to 32 letters, digits, `-` or `_`. Use a new one for each place and each
month (`x-jan`, `itch-devlog-2`), so a second post can be told from the first.

## Step 1. The pilot

They are people you know, so ask them in your own words. What to ask for:

- One short story, alone, to its ending. About ten minutes.
- After turn 3, one sentence: "what are you trying to do in this story?" If two of three
  cannot say, that is the pilot's most important finding.
- One evening at a table in a group chat you already share.

Make them Founders when they have played: `paracosm founder pilots --yes --days 30`
numbers them and gives each the Worldbuilder plan for thirty days.

## Step 2. The cold test: ten strangers

Asking for testers is welcome in most places where asking for players is not. Say what
it is, how long it takes, and what you want back.

> I've built a story game that runs in Telegram, told by an AI Game Master. You pick a
> story or describe a world, say what you do, and real dice settle what is uncertain.
> Each story can end more than one way, and the first takes about ten minutes. I'm
> looking for ten adults (18+) to play one story with nobody helping, and tell me the
> moment it lost them. It is free. Reply or message me and I'll send you an invitation.

One invitation each, so that a link cannot be passed around:

```sh
paracosm invite new --note "cold test 3, from the solo forum"
```

What you need from each: did they finish, could they say their goal after turn 3, and
would they rather continue this or a plain chatbot given the same premise. Seven of ten
finishing is the gate. `paracosm gates say` records the answers only you can know.

## Step 3. The quiet opening, place by place

Start with the first two rows. Add one new place a week, and only while the desk stays
answered.

| Place | Why it fits | What to post | Mind |
| --- | --- | --- | --- |
| Your own Telegram channel (the dev log) | The game's one home. Everything else points here | What changed this week and what is next: `paracosm news draft` prints the facts | It is yours: no rules but your own. Comments on |
| The Daily, wherever you already post | A serial people can follow. Every post is playable in one tap | Yesterday's result and today's premise, with the Daily's link | Never spoil how a chapter can end |
| Solo role-playing and tabletop communities | The audience the game is for: people who want a fair game with no group to hand | A devlog post as yourself: what you built, what is hard, what you want to know | Read each place's rules on the day. Many allow your own work only in a weekly thread, or after you have taken part. Say that an AI writes the stories: some places do not want that, and it is better to learn so from the rules than from the replies |
| Interactive-fiction communities | People who care about a fair parser, a proper ending and good prose | The design problem, not the product: how the game commits a check before the dice roll | The same. They will test whether the dice are honest: `/rolls` shows every roll |
| An itch.io page with a devlog | A page that lasts, where this audience already looks | One paragraph, three screenshots of a starter world, the link | A page for a game played elsewhere should say so in its first line |
| Telegram's own directories | People there are already in Telegram | The bot's description and picture, set once in @BotFather | A bot is listed in the Mini App Store only once it has a main Mini App, which you set in @BotFather when the site is up (`RUNBOOK.md`, "The site") |
| The people who keep comparison lists of AI story games | Where someone choosing between these games already looks | A short note, once: what it is, what is different, a link, and that you will answer questions | One message. Never a second if there is no answer |

Not yet: paid ads, the stores, anything that needs the iPhone app, and anywhere you
would have to post more than once to be seen.

### Drafts to rewrite

These are in your voice, the maker's, and not the Game Master's: a post is a person
talking. What they lead with follows [the brand notes](../design/BRAND.md): a story with
more than one ending, where your choices and your luck decide which. They do not call
it a tabletop game with an AI in it, which is where every other game of the kind stands.

**The dev log, on opening day**

> The doors are open. Paracosm is a story game in your Telegram, told by an AI Game
> Master: pick a story, or describe a world of your own. You choose, the dice have their
> say, and each story can end more than one way. The first takes about ten minutes and
> is free. It is for adults, and I read every note you send with /feedback. Start here:
> [link]

**The Daily, each day**

> Last night on the river: 62% let the lantern burn down to save the child. Tonight a
> mapmaker asks to be rowed to an island that is not there. Five minutes, one go each:
> [link]

**A devlog post for a role-playing community**

> For a year I've run text adventures for friends over Telegram, and the same thing kept
> going wrong: three scenes in, nobody could say what they were trying to do. So I rebuilt
> it around that. Every story now has a goal you can see, a clock, three chapters and an
> ending that depends on what you chose, and the dice are rolled by code before the
> narrator knows the result, so it cannot fudge them. An AI writes the scenes; the rules
> are not up to it. It is free to try and I would like to know where it loses you. [link]

**A note to someone who keeps a list**

> I make Paracosm, a text-adventure game master that runs inside Telegram, alone or with
> a group chat. Two things set it apart from the others I know of: the dice and the
> difficulty are fixed in code before the story is written, and every story is planned to
> end. It is free to try. If it belongs on your list I would be glad, and I am happy to
> answer anything: [link]

## Each week

1. `paracosm link` and `paracosm stats --days 7`. Which place brought players who
   finished a story? That is the number that matters. A place that brings many who leave
   at turn 1 is telling you about the first scene, not about the place.
2. Drop the weakest place. Post again in the best one, if its rules allow and you have
   something new to say.
3. Answer the desk before anything else. A player who was answered tells a friend.
4. Read what the cold testers and new players said at turn 3. If they cannot say their
   goal, fix that before finding more players.

## When to stop and look

| What you see | What it means |
| --- | --- |
| Fewer than six in ten stories reach an ending | Something in the first story is losing people. More players will not help yet |
| Players finish and do not come back | The second story is the question: what did the ending offer them next? |
| Free play is running short (`paracosm budget`) | New players wait in line first, and nobody mid-story is cut off. Raise it (`paracosm set budgets.free_play 75`) or slow the posting |
| A post works far better than expected | The waiting line and the daily limit on new players hold the cost. Watch `paracosm health`, answer the desk, and leave the limits alone for a day |

The plan's own numbers for whether a first quarter is worth continuing are in
`docs/launch/RUNBOOK.md`, under the review 28 days after first payments.
