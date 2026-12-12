# When a rights holder writes

Paracosm lets a player describe any world, including one "in the spirit of" a film, show,
book or game they love. The game is built to riff and never to copy: its own plot and
people, the property's tone, and a look described in plain words instead of a brand name.
Nothing the game sells or shows in public uses anyone else's property.

That lowers the risk. It does not remove it. If the owner of a work objects to its being
used here, this is what to do. It takes a few minutes, and nothing in it deletes
anything.

This guide is the mechanics. It is not legal advice. If the letter threatens a claim, or
asks for money or for players' details, talk to a lawyer before you answer it.

## 1. Block the work

```sh
paracosm takedown add "Name of the work" --alias "Another name it goes by" --note "who asked, and when"
```

Add `--alias` once for each other name: a short title, a series name, a lead character.
The command prints how many tables hold a story that was built on it. From that moment:

| What | What the game does |
| --- | --- |
| A new story on that work | Refused, in the game's own voice: "its owner has asked that it not be used here", with an invitation to describe another |
| A story already being played on it | Its players are told once, by the game and not by the story, that it can be finished |
| Carrying that story on past its ending | Refused. It ends where it ended |
| A chronicle, or any other one-off, for that story | Not sold. One-offs are never sold on a story built on a named work unless you turned that on (`paracosm switch oneoffs_on_inspired`) |
| The Daily, the starter worlds, share cards | Unaffected: all of them are the game's own, and a Daily draft that leans on a named work is refused before you ever read it |

Check the list at any time with `paracosm takedown`. To undo a mistake:
`paracosm takedown remove "Name of the work"`.

What is not built: offering those players the same story carried on under new names. A
story on a blocked work can be finished, and its player keeps their copy of it.

## 2. Answer the rights holder

Write back from the contact address in your terms (`paracosm set legal.contact ...`).
Keep it short and factual. A draft, for you to put in your own words:

> Thank you for writing. Paracosm is a text game in which each player describes the
> story they want. We do not publish, sell or advertise anything based on [the work].
> As of [date], new stories based on it are refused, and stories already in progress
> will not be continued past their endings. If you know of anything else we should look
> at, tell us and we will.

Do not send them any player's name, handle, messages or story. If they ask for those,
that is a question for a lawyer.

## 3. If they complained to Telegram or to Apple instead

A complaint made to the platform can take the bot or the app down without anyone writing
to you first.

| What happened | Do |
| --- | --- |
| Telegram restricts or removes the bot | Answer through the channel Telegram names in its notice, saying what step 1 did. Players' stories are safe on your server whatever happens to the bot. If it is not restored, `paracosm takeover` moves the game to a new bot with every story intact. A new bot cannot write to anyone first, so say where the game went in your channel: each player who presses Start on the new bot finds their stories there |
| Apple removes the app or rejects an update | Answer in App Store Connect's Resolution Center with the same facts. Telegram keeps running meanwhile |
| People have paid, and the bot or app is gone | The record of every charge is in your backups and can be printed a month at a time: `paracosm statement charges.csv --month 2027-01`. `paracosm payments` lists them with what became of each. Refund Stars with `paracosm refund <charge id> --yes` while the bot's token still works. Apple refunds its own purchases |

## 4. Afterwards

- Put the letter, your reply and the date in a folder outside the repository.
- If the same owner writes about another work, repeat step 1. If you would rather not
  host stories on anything of theirs, add each of their works by name: the list matches
  names, not owners.
- If a pattern appears (many players asking for one work), that is worth a line in the
  weekly notes, and a reason to feature an original world in the same spirit.

## What the game promises players about this

The content policy says it plainly: describe any world you like, the game tells a new
story in that spirit and does not reproduce anyone's text, scenes or characters, and a
story built on a work whose owner objects can be finished but is not carried on. The
terms tell a rights holder where to write and what you will do. Both are in
`docs/legal/`.
