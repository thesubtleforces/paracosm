# Experiment cards

Two tests, each with a number that says whether to go on. They are items 1 and 2 of the
treasury's backlog, written against what the game can measure about itself.

The treasury's own card template is in another repository, which could not be read from
where these were written. The fields below are the ones its plan names (what is tested,
on whom, for how long, with what budget, what counts as a pass, what ends it early). If
its template orders them differently, move them: nothing here depends on the layout.

| Card | Tests | Passes at |
| --- | --- | --- |
| [01-a-plan-at-the-limit.md](01-a-plan-at-the-limit.md) | Will the people already playing pay for a plan? | 5 of them paying, 28 days after payments open |
| [02-the-chronicle.md](02-the-chronicle.md) | Will a player pay once for an illustrated record of a story they finished? | 1 chronicle for every 10 finished stories |

Both start on the same day: the day `payments_enabled` is switched on. Both are read with
one command, 28 days later:

```sh
paracosm gates review
```

Two rules from the treasury apply to both:

- **Revenue counts when a statement confirms it.** The game's own books are a claim.
  `paracosm reconcile` checks them against Telegram's list, and Telegram holds Stars for
  up to 21 days before they can be withdrawn.
- **You approve the first offer.** The words a player is shown are in
  `engine/strings/en.toml`: `[plans]` is the card with the plans, and `offer` under
  `[chronicle]` is the chronicle's. Read them before `offers_enabled` goes on. Nothing is
  offered until then. To see them as a player does, at 1-Star prices and with you as the
  only buyer: `paracosm paytest on`.
