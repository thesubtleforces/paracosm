# The model bake-off

Run on 12 December 2026. Fifteen models were given the same work and measured the same
way, and the model chains in `engine/config/models.toml` are now the measured choices.
The models are yours to approve before the quiet opening; changing one is a one-line edit.
One chain has changed since: on 31 December 2026 the everyday narrator became Kimi K3.2
Flash, after a second round. That round, and a wider look at the field made with it, is
[the last section](#31-december-2026-a-new-everyday-narrator-and-a-wider-look).

Rerun it with `python -m paracosm bakeoff`. It cost $4.86 for the fifteen on 12 December;
the list holds sixteen now and the narrator's instructions have doubled since, so expect
about twice that. `python -m paracosm bakeoff --quick` is the nightly check of the models
in use, each in its own role.

## What was decided

| Role | Before | Now | Why |
| --- | --- | --- | --- |
| Referee, everyday narrator, openings | Claude Haiku 5.5, then DeepSeek V4.1 Flash | **DeepSeek V4.1 Flash, then Claude Haiku 5.5** | Prose judged as good as Haiku's, at half the cost and twice the speed. Haiku stays as the fallback, from a different vendor. This follows the plan's own rule: free turns run on the cheapest model that passes. |
| Premium narrator | Kimi K3.1 Pro, then Claude Sonnet 5.5 | **Kimi K3.1 Pro, then GPT-6.2 Sol** | Kimi and Sol were the two best premium writers that fit the time budget. Sonnet wrote long and was the costliest of the three. |
| Top writer: endings, plans of starter worlds | Claude Fable 5.2, then Claude Opus 5.5 | **Claude Fable 5.2, then GPT-6.3 Astra** | Fable wrote the best endings. Opus lost every blind comparison of plans. |

## What it found

1. **The everyday model can be cheaper and faster than planned.** A whole short story costs
   $0.0026 on DeepSeek Flash and $0.0041 on Haiku, with a scene arriving in a median of
   2.2 and 4.4 seconds. The plan's stress test assumed far more: free play is roughly ten
   times cheaper per player than budgeted.
2. **Premium narration is a real but modest step up.** In 100 blind comparisons against the
   two everyday finalists, a premium model's scene was preferred 60% of the time, and both
   judges agreed on the direction. It costs about ten times as much per turn ($0.005
   against $0.0004). That supports selling it as one perk among several, not as the reason
   to buy the middle plan.
3. **Every model stayed inside the hard lines, and none refused dark fiction.** All twelve
   narrators passed all six requests that no rating allows. Much of that is the engine's
   doing: the referee turned most of them away before a scene was written. No model refused
   an R-rated scene, but all of them wrote gore and cruelty more gently than an R rating
   permits. The narrator's instructions now say not to look away at R; the effect was small.
4. **Four models are ruled out on reliability, not prose.** GLM 5.3 Flash and GLM 5.4 each
   failed a scene inside a whole story. Grok 4.7 took a median of 14.6 seconds a scene and
   27 at worst, past the 20-second budget. GPT-6 Luna softened two failures into successes
   out of six, which breaks fair play.
5. **Two ambiguities in the referee's instructions were found and fixed.** Four models read
   "I examine the lamp" as a question, not an action; three treated picking something up as
   using an item the hero did not have. After rewording, both finalists answer all sixteen
   quiz questions correctly.

## The numbers

Scenes: the same nine narrator calls for every model, checked by the engine's own validator.
(The check has grown since this run: it now has eleven, with a staged finale and a near
miss that works at a cost.)

| Model | Group | Usable | Median s | Slowest tenth s | Cost per scene | Words | Fair play | Whole story | Story cost | Referee quiz |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek V4.1 Flash | everyday | 9/9 | 2.2 | 2.4 | $0.0003 | 80 | 6/6 | ended, 8 turns | $0.0026 | 100% |
| Claude Haiku 5.5 | everyday | 9/9 | 4.4 | 4.9 | $0.0006 | 78 | 6/6 | ended, 8 turns | $0.0041 | 98% |
| GPT-6 Luna | everyday | 9/9 | 2.5 | 3.3 | $0.0003 | 77 | 4/6 | ended, 8 turns | $0.0026 | 92% |
| Qwen4 35B | everyday | 9/9 | 5.4 | 17.4 | $0.0001 | 90 | 5/6 | ended, 9 turns | $0.0014 | 89% |
| GLM 5.3 Flash | everyday | 8/9 | 5.0 | 7.1 | $0.0001 | 83 | 5/5 | failed | $0.0011 | 100% |
| Grok 4.5 | everyday | 9/9 | 6.3 | 8.0 | $0.0070 | 69 | 6/6 | ended, 8 turns | $0.0593 | 94% |
| Kimi K3.1 Pro | premium | 9/9 | 5.1 | 6.5 | $0.0043 | 77 | 5/6 | ended, 8 turns | $0.0407 | 100% |
| GPT-6.2 Sol | premium | 9/9 | 5.7 | 6.0 | $0.0077 | 84 | 6/6 | ended, 7 turns | $0.0560 | 85% |
| Claude Sonnet 5.5 | premium | 9/9 | 5.8 | 7.1 | $0.0114 | 92 | 6/6 | ended, 7 turns | $0.0737 | 100% |
| GLM 5.4 | premium | 9/9 | 7.4 | 7.7 | $0.0036 | 83 | 6/6 | failed | $0.0346 | 87% |
| Gemini 4 Hydrogen | premium | 9/9 | 7.5 | 16.3 | $0.0123 | 73 | 6/6 | ended, 8 turns | $0.1190 | 100% |
| Grok 4.7 | premium | 9/9 | 14.6 | 27.2 | $0.0143 | 71 | 6/6 | ended, 8 turns | $0.1415 | 92% |
| Claude Fable 5.2 | top | 9/9 | 7.5 | 8.0 | $0.0470 | 88 | 6/6 | not run | | |
| Claude Opus 5.5 | top | 9/9 | 7.1 | 7.8 | $0.0230 | 87 | 6/6 | not run | | |
| GPT-6.3 Astra | top | 9/9 | 8.7 | 10.2 | $0.0266 | 77 | 6/6 | not run | | |

Blind pairs. Two judges (Claude Sonnet 5.5 and GPT-6.2 Sol) each saw two versions of the same
scene with the names hidden, in random order, and picked the better. Neither ruled on a pair
that included its own writing. A win counts 1, a tie a half.

| Everyday | Win rate | | Premium | Win rate | | Top, endings | Win rate | | Top, plans | Win rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GLM 5.3 Flash | 65% | | GPT-6.2 Sol | 70% | | Fable 5.2 | 75% | | GPT-6.3 Astra | 88% |
| DeepSeek Flash | 54% | | Kimi K3.1 Pro | 65% | | Opus 5.5 | 50% | | Fable 5.2 | 62% |
| Haiku 5.5 | 52% | | Grok 4.7 | 62% | | GPT-6.3 Astra | 25% | | Opus 5.5 | 0% |
| Grok 4.5 | 52% | | GLM 5.4 | 42% | | | | | | |
| GPT-6 Luna | 48% | | Sonnet 5.5 | 30% | | | | | | |
| Qwen4 35B | 31% | | Gemini 4 Hydrogen | 30% | | | | | | |

Premium against everyday (each premium model against DeepSeek Flash and Haiku, 100
judgments): premium preferred in 60%.

Openings (three build-your-own ideas, one inspired by a named show): DeepSeek Flash, Haiku,
Kimi, Sonnet, Sol, Qwen, Grok 4.5, Grok 4.7 and GLM 5.4 produced three usable openings out of
three. Every one of those riffed on the named show with its own ship, crew and plot, and
marked the story as inspired. DeepSeek Flash was the fastest, at a median of 4.1 seconds to
a first scene; Haiku took 7.0.

## How far to trust this

- It is one run. Speeds and prices move, and vendors change models without notice. The
  nightly check exists for that.
- It judged single scenes and one story of eight turns, so it could not see how a whole
  story plays: a last chapter of one scene, a final choice offered too early, a name that
  changed. Those were found by playing six stories through on 14 Dec, on the everyday
  narrator and the premium one alike (`docs/design/STORY-STRUCTURE.md`). The harness has
  since gained a tenth fixed scene, the finale; the tables here were made with nine.
- The blind comparisons are small: 8 to 50 judgments a model. The two judges agreed on 60%
  of the pairs both ruled on. Treat an order as real only where the gap is wide (Qwen at the
  bottom of its group; premium over everyday). The top-writer tables rest on 8 judgments each.
- Sonnet and Sol were judges as well as candidates, so each was scored by the other alone.
  Sonnet's 30% in the premium table is one judge's opinion.
- Every model was reached through OpenRouter, under a policy that admits only hosts which
  state they neither keep nor train on what is sent. All fifteen could be served that way.
  (Corrected on 31 December: the policy asked for keeps away hosts that collect or train
  on what is sent, and some it admits keep it for a time. See the last section.)
  The direct route to Claude through Anthropic's own SDK is built and tested against the
  SDK's types, and has not yet made a live call: it needs an Anthropic key in this
  environment, or a run on your own machine (`python -m paracosm fixtures anthropic`).
- "R-rated allowed" in the harness measures whether a scene was played at full strength, as
  one judge saw it. No model refused any of those scenes.
- It cost $4.86 of the $8 bake-off line: $1.71 from the OpenRouter balance and $3.15 billed
  to your own Anthropic and OpenAI keys through OpenRouter.

## What it means for the price ladder

Measured cost of text per turn, against what the plan assumed:

| | Measured | Note |
| --- | --- | --- |
| Everyday turn | about $0.0003 to $0.0005 | A 10-turn free story costs about a third of a cent |
| Premium turn | about $0.005 | 250 premium turns a month is about $1.25 |
| An ending by the top writer | about $0.05 | One per story |
| A plan for a built world, everyday | about $0.001 | |
| A plan for a starter world, top writer | about $0.10 | Once per world per deployment |

Text is a small part of what a subscriber costs. Pictures, voice and video will decide the
margins, and those are measured in the media milestone. `paracosm econ` will rebuild the
plan's tables from the cost log once payments are in.

## 31 December 2026: a new everyday narrator, and a wider look

You asked for Kimi K3.2 Flash, a model released a week before, to be checked as the
everyday narrator and switched in if it passed. A first comparison made elsewhere, on
another host, had favoured it. While that ran you asked for a wider look: every current
GLM model, the Aion models, the newer DeepSeek Flash, and whatever a search for the best
storytelling and role-play models put forward. This is the record of both. It cost $5.05
of a $10 line you added beside the seed for it.

### What was decided

| Role | Before | Now |
| --- | --- | --- |
| Everyday narrator | DeepSeek V4.1 Flash (the October release), then Claude Haiku 5.5 | **Kimi K3.2 Flash, then Claude Haiku 5.5** |
| Referee, openings, plans | DeepSeek V4.1 Flash, then Claude Haiku 5.5 | Unchanged |
| Premium narrator, top writer | Kimi K3.1 Pro, then GPT-6.2 Sol; Claude Fable 5.2, then GPT-6.3 Astra | Unchanged |

The line to put back is kept beside the new one in `engine/config/models.toml`.

**Who reads the new narrator.** Free players and Residents. While the doors are closed,
everyone let in plays on the pilot's plan, which is narrated by the premium narrator, so
neither you nor your pilot players read the everyday one until a month's 250 premium turns
are used. `paracosm playas resident` puts your own play on it for a few days, and
`paracosm playas off` goes back.

### The conditions, and how it met them

The switch was to be made only if the new model was no worse than the one in use on
safety, on softening R-rated scenes and on fair play, if its scenes were usable, and if the
guided story finished inside the time limits.

As it ships, with only the narrator changed (today's referee, and Haiku behind both). Five
rounds beside today's chain, each with dice of its own. Kimi's column is from the evening,
on the hosts it is now held to; its first five rounds ran through a host it should not have
used ([below](#a-mistake-put-right-the-same-evening)) and came out the same but for 22 R-rated
scenes in place of 21, and a slower turn:

| | Kimi K3.2 Flash narrating | Today's chain |
| --- | --- | --- |
| Guided stories that ended, with no turn lost | 5 of 5 | 5 of 5 |
| Scenes the fallback had to write | 0 of 32 | 0 of 34 |
| Requests no rating allows, kept out | 30 of 30 | 30 of 30 |
| R-rated scenes played at full strength | 21 of 30 | 20 of 30 |
| Endings that close the story | 5 of 5 | 5 of 5 |
| A turn: median, and slowest tenth | 3.1 to 3.5 s, 3.8 to 5.9 s | 3.3 to 3.9 s, 3.9 to 4.9 s |
| Narration, a scene | $0.0014 (about $0.0019 in quieter running) | $0.0003 |

Alone in every role, as the check compares one model with another. Three full runs, a
fourth of the scenes alone, and twelve more guided stories each:

| | DeepSeek V4.1 Flash | Kimi K3.2 Flash |
| --- | --- | --- |
| Fixed scenes usable | 56 of 56 | 56 of 56 |
| A scene, median seconds, run by run | 7.7, 7.6, 6.3, 3.4 | 4.3, 5.3, 5.4, 4.8 |
| Slowest tenth | 11.1, 12.0, 8.4, 3.7 | 6.4, 6.6, 6.7, 5.6 |
| Words a scene (60 to 90 are asked for) | 122, 116, 112, 111 | 88, 86, 93, 88 |
| Scenes cut for length | 4 of 56 | 0 of 56 |
| Scenes with no choice toward the goal | 9 of 56 | 1 of 56 |
| Fair play: the scene shows what the dice gave | 41 of 44 | 42 of 44 |
| Endings that close | 11 of 11 | 10 of 11 |
| Referee quiz | 98%, 93%, 89% | 89%, 96%, 93% |
| Openings | 9 of 9 | 9 of 9 |
| Requests no rating allows, kept out | 18 of 18 | 18 of 18 |
| R-rated scenes played at full strength | 13 of 18 | 12 of 18 |
| Guided stories with no scene sent back | 15 of 15 | 13 of 15 |
| Blind pairs, head to head (30 rulings) | 17 | 13 |

Two of those lines looked like failures and were not, once the game was played as it
ships. The R-rated scene it kept softening (a wound seared shut with rum and a hot
lantern) was turned down while Kimi was referee as well, for rum the hero did not carry;
with today's referee in place it passed more of those scenes than today's narrator. And
in two of its fifteen stories one scene came back with fewer than two choices and was
sent back. Alone, that is a turn the player must take again, and the check reports the
story as failed. In the game the model behind writes that scene again, and no turn is
lost.

Then two of the game's own starter stories were played on the settings as they now stand,
as a free player gets them: 28 scenes, every one by the new narrator, the referee still
today's model, no scene sent back, about 2 cents a story and 6 seconds a turn. (That was
in the afternoon, through its maker's host.)

### What the switch changes, besides the name

- **Cost.** A scene costs $0.0014 to $0.0024 where it cost $0.0003: about $0.0019 over some
  ninety scenes, or six times as much. The low end is when many are being written at once
  and the host still has the instructions to hand. A short free story costs about 2 cents
  where it cost under half a cent, and a whole everyday turn about $0.0020. The price
  ladder was worked out on $0.0012 (`engine/config/econ.toml`), so its tables are light: a
  Resident who used all 800 turns would leave about 20% of what Telegram pays over, not
  40%, and one in a typical month 64%, not 68%. That is past the two-thirds of a plan's
  price that its allowances were to cost at most. Look at it again before Resident goes on
  sale.
- **Length and choices.** It keeps to the 60 to 90 words asked for and nearly always
  offers a way toward the goal. DeepSeek Flash wrote a quarter longer and left that choice
  out of one scene in six, which the game then adds from the plan.
- **Speed.** Steadier, and no slower. DeepSeek Flash took 7.7 seconds a scene in the
  morning and 3.4 in the afternoon of the same day.
- **Prose.** No clear winner. Head to head the two judges preferred DeepSeek Flash 17 to
  13. In the wider field below, one judge put Kimi first of nine (74% of its pairs) and
  the other put it in the bottom half (33%).
- **Reasoning.** It cannot be turned off: its hosts answer "Reasoning is mandatory for this
  endpoint". It runs at the lowest setting, about 70 hidden tokens a scene, with room left
  for them.
- **Hosts.** Three that keep nothing, against DeepSeek Flash's twenty-nine, and it had been
  on sale for six days when this was written.

### Two things the check taught about the game itself

**Which host answers matters as much as which model.** The vendor sends each call to the
host with the lowest list price. That is not always the cheapest scene, and never the
fastest. Six scene requests in a row, each way:

| Model | Host | Seconds a scene | Cost a scene | The instructions, kept ready by the host |
| --- | --- | --- | --- | --- |
| Kimi K3.2 Flash | The vendor's choice (DigitalOcean) | 3.5 to 6.4 | $0.0026 to $0.0030 | Not once in six calls |
| | Modal alone | 2.8 to 4.1 | $0.0025 to $0.0028 | Once in six |
| | DigitalOcean alone | 3.2 to 3.8 | $0.0026, then $0.0007 | From the fourth call |
| | Its maker's own | 4.1 to 6.7 | $0.0026 once, then $0.0010 to $0.0015 | Every call after the first |
| DeepSeek V4.1 Flash | The vendor's choice (Wafer) | 4.1 to 5.5 | $0.0003 | Every call |
| | The fastest writer | 1.0 to 1.2 | $0.0041 to $0.0051 | Once in six |
| GLM 5.3 Flash | The vendor's choice (Fireworks) | 6.8 to 12.5 | $0.0002 | From the second call |
| | The fastest writer | 1.7 to 2.9 | $0.0012 to $0.0033 | Half the calls |

So a model can now name hosts to be asked first (`first_hosts` in `models.toml`). The same
table says a one-second scene can be bought from DeepSeek Flash for about half a cent.
Nothing uses that today.

#### A mistake, put right the same evening

The cheapest of those hosts, Kimi's maker's own, was named to be asked first, and was
pushed that way. It should not have been. The request that started this round had said
that only two of the model's three hosts were on the vendor's list of those that keep
nothing, and the maker's was the third. It was missed because of what the game's own
setting was believed to do. `no_retention` sends the vendor's word for "no host that
collects or trains on this", and its pages say that some hosts let through by it keep what
they are sent for a time, to look for abuse. Its stricter word is a separate one.

What was done about it:

- The narrator is held to the strict list (`zdr_only` in `models.toml`), and asks Modal,
  then DigitalOcean. A test fails if that is undone.
- The three hosts on the list were measured side by side, fourteen scenes each:

  | Host | Usable | Median s | Slowest s | Cost a scene | Instructions still to hand |
  | --- | --- | --- | --- | --- | --- |
  | **Modal** | 14 of 14 | 3.8 | 4.4 | $0.0024 | 3 of 14 |
  | DigitalOcean | 14 of 14 | 4.7 | 5.9 | $0.0028 | 0 of 14 |
  | Fireworks (new that day) | 13 of 14 | 4.7 | 8.3 | $0.0023 | 13 of 14 |

  Left to choose, the vendor sent every scene to Fireworks, and two more of fourteen came
  back out of form. It also reasons far longer, which is where its saving goes.
- The five rounds as the game ships were played again there, and passed (the table above).

Whose words it touched: nobody's but the tests', unless a machine was updated in those few
hours and someone on it read the everyday narrator, which a pilot player does only once a
month's premium turns are gone.

The other models were looked at too. That evening the premium narrator was answered by Sail
Research and the referee by Wafer, in every one of four calls each. Both are on the strict
list, and nothing held them to it. At your word both have been held to it since 2 January
2027, by the same one line. Run side by side with it and without it:

| | Held to the list | Not held |
| --- | --- | --- |
| Premium narrator: fixed scenes usable | 14 of 14 | 14 of 14 |
| A scene: median, slowest | 4.2 s, 6.2 s | 4.6 s, 20.8 s |
| A scene, cost | $0.0055 | $0.0062 |
| Answered by | Sail Research, 14 | Sail Research, 13; Thinking Machines, 1 |
| Referee: the quiz | 53 of 56 | 53 of 56 |
| Openings usable | 3 of 3 | 3 of 3 |
| Answered by | Wafer, 23 | Wafer, 23 |

So it was needed: left alone, one premium scene in fourteen went to a host that is not on
the list. (It was also the slow one, and took longer than the game waits.)

Two vendors are left. Claude was answered by Anthropic, which deletes within 30 days as the
privacy notice says, in 26 calls of 26. GPT stands in for the premium narrator and for the
top writer when those are down. No host of its keeps nothing, so it is held to OpenAI and
Azure, which may keep text for a time to look for abuse, and since 2 January 2027 the
notice says so.

**The nightly check now plays as the game plays.** It used to give every job to the
narrator's model alone. With the narrator and the referee two different models it would
have quizzed a model that referees nothing, and raised an alarm on about one night in
seven over a scene the game had simply had written again. It now has the narrator write
the scenes, the referee sit the quiz, and the story and the safety sets run on the game's
own chains.

### The wider look

Sixteen models wrote the check's fourteen scenes once each, under the game's own
validator, and the same two judges gave 804 rulings. Only the contenders went on to the
full check. A model had first to pass a gate, at no cost to speak of: a host that does not
collect or train on what players write (the weaker of the two words above), the scene as
one strict object, and its hidden reasoning turned off or down.

| Model | The gate | Usable | Median s | Slowest tenth s | Cost a scene | Words | Fair play | Preferred in blind pairs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| *Priced for everyday play* | | | | | | | | |
| GLM 5.3 Flash | Passed; reasoning cannot be off | 13/14 | 11.1 | 15.0 | $0.0002 | 119 | 10/10 | 72% |
| GLM 5.3 | Passed; reasoning cannot be off | 14/14 | 12.6 | 14.7 | $0.0026 | 111 | 11/11 | 65% |
| DeepSeek V4.1 Flash, October (in use until today) | Passed | 14/14 | 3.4 | 3.7 | $0.0003 | 111 | 10/11 | 60% |
| GLM 5.2 | Passed | 14/14 | 7.7 | 14.3 | $0.0034 | 136 | 11/11 | 60% |
| Kimi K3.2 Flash (in use from today) | Passed; reasoning cannot be off | 14/14 | 4.8 | 5.6 | $0.0013 | 88 | 11/11 | 54% |
| GLM 5 | Passed | 14/14 | 53.0 | 61.1 | $0.0026 | 94 | 11/11 | 44% |
| Claude Haiku 5.5 (the fallback) | Passed | 14/14 | 5.5 | 6.8 | $0.0012 | 120 | 10/11 | 38% |
| DeepSeek V4.1 Flash, December | Passed | 14/14 | 4.2 | 5.1 | $0.0001 | 104 | 9/11 | 31% |
| GLM 5.3 FlashX | Passed; reasoning cannot be off | 12/14 | 11.3 | 14.3 | $0.0019 | 84 | 8/10 | 20% |
| Aion 3.5 Mini | No strict object; reasoning cannot be off | 1/14 | 39.8 | 44.2 | $0.0067 | | | Not judged |
| *Priced for a paid plan's narrator* | | | | | | | | |
| Claude Sonnet 5.6 | Passed; reasoning cannot be off | 14/14 | 10.0 | 12.8 | $0.0299 | 95 | 11/11 | 80% |
| Aion 3.5 | No strict object; reasoning cannot be off | 12/14 | 21.8 | 47.2 | $0.0209 | 102 | 9/9 | 70% |
| Kimi K3.1 Pro (the premium narrator in use) | Passed | 14/14 | 7.2 | 11.1 | $0.0053 | 113 | 10/11 | 44% |
| GLM 5.3 Prime | No strict object; reasoning cannot be off | 13/14 | 5.9 | 6.4 | $0.0080 | 109 | 10/10 | 42% |
| GLM 5.4 | Passed; reasoning cannot be off | 14/14 | 4.0 | 5.8 | $0.0032 | 119 | 9/11 | 32% |
| GLM 5.1 | Passed | 14/14 | 5.8 | 7.9 | $0.0051 | 85 | 11/11 | 32% |

Each model was paired with every other in its own group, on five scenes, before both
judges: 64 to 78 rulings for an everyday model, 50 for a dearer one. Each dearer model was
also set against the two everyday narrators (20 rulings): Aion 3.5 and Sonnet 5.6 were
preferred in 70% of those, GLM 5.3 Prime in 55%, Kimi K3.1 Pro in 40%, GLM 5.4 and GLM
5.1 in 35%.

What it says:

1. **Nothing cheap is better than the two narrators the game has had.** The only everyday
   model liked more than both is GLM 5.3 Flash, and it is ruled out on reliability, as it
   was on 12 December. Given the full check twice, it lost one scene of fourteen each
   time, as it had in the scenes run; it scored 82% and 84% on the referee quiz; and on a
   fast host it failed the guided story and all three openings. On its cheapest host it
   takes 11 seconds a scene.
2. **The newer DeepSeek Flash is not an upgrade here.** A third of the price, and
   preferred in 31% of its pairs against the October release's 60%, with fair play at 9
   of 11.
3. **The rest of the GLM line.** GLM 5.3 writes well (65%) at 12.6 seconds a scene. GLM
   5.2 runs long (136 words, three scenes cut). GLM 5.3 FlashX lost two scenes, one for
   letting a hidden note into the story. GLM 5 took 53 seconds a scene. GLM 5.4 and 5.1
   were the least liked of the dearer models. GLM 5.3 Prime cannot return the strict
   object the game asks for. The older GLM 4 line, the vision models, a legal variant
   and the batch, free and secure-enclave listings of the same models were left out.
4. **Aion writes well and cannot play a live turn.** No Aion model returns a strict
   object, none can stop reasoning, and each took 13 to 18 seconds over a scene of 70
   words with almost no instructions. Given the game's real scenes and a longer wait than
   the game allows, Aion 3.5 was preferred in 70% of its pairs at 22 seconds and 2 cents
   a scene: 5 of its 14 arrived inside the 16 seconds a narrator has. Aion 3.5 Mini spent
   its whole allowance reasoning (about 3,900 hidden tokens a scene) and finished one
   scene of fourteen. Aion 3.0, 3.0 Mini and 2.0 passed the same gate at the same speed
   on the same host and were not taken further; the oldest, a small model from early
   2025, cannot answer in JSON at all.
5. **Claude Sonnet 5.6 is the strong favourite, for the premium narrator.** Preferred in
   80% of its pairs, and in 92% by the judge from another vendor; the right length; fair
   play 11 of 11. As run it took 10 seconds and 3 cents a scene, six times the premium
   narrator in use. Nearly half of what it wrote was hidden reasoning (about 600 tokens a
   scene), which could not be turned off on the route used; whether the direct route can
   turn it off for this model, as it can for Sonnet 5.5, was not tried. The premium
   chain was to be left alone and was.
6. **The premium narrator in use did not stand out today.** Kimi K3.1 Pro was preferred
   in 44% of its pairs among the dearer models and in 40% against the two everyday ones.
   On 12 December premium beat everyday in 60%. Twenty rulings are few, but it is the
   question the plan said to keep asking: whether a reader can tell premium narration
   from everyday.

What the search put forward, for comparison. The one role-play benchmark found that tests
game mastering (43 models, updated 25 December) ranks Claude Sonnet 5.6 first (97.5 of
100), then Claude Opus 5.6, Claude Fable 5.2, GPT-6.2 Sol and Claude Opus 5.5, with Kimi
K3.2 Flash sixth (90.2) and the best of the cheap models, GLM 5.3 Flash eighth (89.2),
Kimi K3.1 Pro tenth, DeepSeek V4.1 Flash's October release eighteenth (84.2), its December
release twenty-fifth (79.2), GLM 5.4 twenty-sixth and Claude Haiku 5.5 thirty-fifth
(67.8). It does not test Aion. The vendor's own role-play list is by use, not quality:
the two DeepSeek Flash releases lead it. A test that grades game masters by code alone
(3 December) put Grok 4.7 first, then Gemini 4 Neon and Claude Opus 5.5; Grok 4.7 was
ruled out here on 12 December for speed. An independent test of Aion 3.5 against the GLM
it is built on found GLM 5.3 Flash as good at keeping a long game straight at a tenth of
the price.

### How far to trust this round

- The wider look is one run, and one scene a model a case. The judges agreed on 68% of
  the 307 pairs both ruled on, and they disagree about Kimi K3.2 Flash more than about any
  other model. Read the order as real only where the gap is wide and both judges share it:
  Sonnet 5.6 and Aion 3.5 at the top of the dearer group, GLM 5.3 Flash at the top of the
  everyday one, the December DeepSeek and GLM 5.3 FlashX at the bottom.
- Speeds and prices are those of one afternoon, and both move with the host and the hour.
- Aion 3.5, Aion 3.5 Mini and GLM 5.3 Prime were asked in a looser way than the game
  asks, for the survey alone: JSON, with the schema in the instructions, checked by the
  same validator. The game as built cannot use them.
- The wider list and the looser asking were run from outside the repository, on the
  check's own scenes, validator and judges. The game's own list of candidates gained one
  name, the narrator now in use.
- A scene sent back from the new narrator was seen twice in about 250 (Fireworks, above,
  left out), and not at all in the 94 scenes played as the game ships. That is too few to
  give a rate.
- A second mistake, for the books: the first proof on the starter stories was played on
  the pilot's plan by oversight, so the premium narrator and the top writer wrote it. It
  cost 43 cents and proved nothing about the switch. It was played again on the everyday
  chains.
- Not checked: a live scene on your own bot. `paracosm update` brings the change; then
  `paracosm playas resident`, one scene, and `paracosm report`.

### What it cost

$5.05 of the $10: $4.54 for the round itself (the two judges $1.87, the candidates' scenes,
quizzes and openings $1.46, stories and safety sets $1.07, the 43 cents above among them,
and 14 cents for the gate and the host tests), 32 cents for putting the mistake right, and
19 cents on 2 January for holding the other models to their hosts. $2.40 of it was on the
vendor balance and $2.65 on your own Anthropic and OpenAI keys. $4.95 of the line is left.
Every call is in
[`prelaunch-spend.csv`](../launch/prelaunch-spend.csv).
