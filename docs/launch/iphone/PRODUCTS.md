# What is sold in the app: the products to make at Apple

> **Draft for the owner's approval.** The ids below are fixed: the game knows each product
> by its id (`engine/config/tiers.toml`), so an id typed differently is a product the game
> cannot see. Names and descriptions are yours to change. Read against Apple's rules on
> 13 December 2026 (guidelines 3.1.1 and 3.1.2).

Products are made in App Store Connect, in your app, under **Monetization**. Nothing here
can be made by a script: Apple has you agree to its Paid Apps agreement first (Business,
in App Store Connect), and until that is in force no product can be bought, even in a test.

## To begin with: two plans, and the chronicle if you sell it

**Subscriptions.** First make one group, then the two plans inside it.

| Field | Value |
| --- | --- |
| Subscription group: reference name | `Paracosm plans` |
| Subscription group: display name (English, U.S.) | `Paracosm plans` |

| | Resident | Worldbuilder |
| --- | --- | --- |
| Reference name | `Resident` | `Worldbuilder` |
| Product ID | `paracosm.resident.monthly` | `paracosm.worldbuilder.monthly` |
| Duration | 1 month | 1 month |
| Level in the group | 2 (the lower) | 1 (the higher) |
| Price (United States) | $4.99 | $14.99 |
| Display name | `Resident` | `Worldbuilder` |
| Description | `Continue any story. Full-length stories.` | `Long campaigns, premium storyteller, voice.` |

Both plans go in **one** group, with Worldbuilder above Resident. That is what lets Apple
move a subscriber up at once and down at the month's end, and stops anyone paying for both
(3.1.2(b)). The game already expects it that way.

**In-app purchase**, only if the chronicle is on sale (`paracosm set sell.chronicle true`):

| Field | Value |
| --- | --- |
| Type | Consumable |
| Reference name | `Illustrated chronicle` |
| Product ID | `paracosm.chronicle` |
| Price (United States) | $1.99 |
| Display name | `Illustrated chronicle` |
| Description | `Your finished story, as an illustrated book.` |

Consumable, because a second chronicle can be bought for a second story. What it buys is a
credit, and the credit never runs out, as Apple requires of anything bought this way
(3.1.1).

## Later, when you open them

A month after first payments, with the Architect plan (`paracosm set sell.architect true`,
`sell.daypass`, `sell.walk`). Make each product at Apple before you switch it on here.

| | Architect | Day pass | Step inside a scene |
| --- | --- | --- | --- |
| Type | Subscription, same group, **level 1** (Worldbuilder becomes 2, Resident 3) | Non-renewing subscription | Consumable |
| Product ID | `paracosm.architect.monthly` | `paracosm.daypass` | `paracosm.walk` |
| Duration | 1 month | (it is a day: the game counts the 24 hours) | |
| Price (United States) | $29.99 | $2.99 | $4.99 |
| Display name | `Architect` | `Day pass` | `Step inside a scene` |
| Description | `Top storyteller, and scenes to step inside.` | `A day of Worldbuilder.` | `Walk around one scene of your story.` |

The day pass is a non-renewing subscription and not a consumable, because it runs out, and
Apple does not let something bought as a consumable run out.

## What Apple asks for beside each product

- **A screenshot for review**: one picture of where the product is offered. Take both on
  your phone during the checklist, where the store's own prices show: the Plans screen
  for the plans, and the offer under a story's ending for the chronicle.
- **Review notes**: paste the "Purchases" paragraph of [`REVIEW-NOTES.md`](REVIEW-NOTES.md).
- **Tax category**: leave what Apple proposes for an app's digital goods.
- **Availability**: United States, like the app.

The first time, products are sent for review **together with the app's version**: on the
version's page, under "In-App Purchases and Subscriptions", add them before you press
Submit. A product left off waits for the next version.

## Apple's smaller cut

Apple keeps 30% of a sale, or 15% for a seller in its Small Business Program, which is for
sellers who earned under a million dollars in the last year. It is one form in App Store
Connect (Business). The plan's numbers assume the 15%.
