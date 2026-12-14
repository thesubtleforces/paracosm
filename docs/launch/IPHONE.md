# Paracosm on the iPhone: what you do, in order

Everything on this side is built: the app, its purchases, its notifications, the one
command that builds it, and the game behind it. **None of it has run on a real phone, or
against Apple, Expo or the purchase provider themselves.** This machine has no phone and
no accounts with any of them. So the order below is also the order in which the unproven
things get proven, cheapest first: your own phone, then test purchases, then other
people, then Apple.

Each step is a command or a tap. Where a step is a form on someone else's site (Apple's,
or the purchase provider's), the values to paste are written out here or in the note it
points to, and nothing is left for you to decide in the form. Those forms cannot be
scripted: Apple gives its agreements and its products only to a person who has signed in.

If anything stops, see "If something stops" at the end, and paste what it printed to
whoever maintains the game.

## Before anything: four things that take days

Start these first. Nothing below can be done without them, and three of them wait on
other people.

| | What | Where | How long |
| --- | --- | --- | --- |
| 1 | Decide who the seller is: you, or a company | Then `paracosm set legal.seller "<the name>"` and `legal.address` | Yours to decide. A company adds weeks to the next line |
| 2 | Join the Apple Developer Program ($99 a year), in the seller's name | developer.apple.com/programs/enroll | A day or two for a person. A company first needs a D-U-N-S number, which can take weeks |
| 3 | Accept Apple's Paid Apps agreement, and fill in its tax and bank forms | App Store Connect, Business | Minutes to fill in; Apple can take a few days to mark it Active. Until it is, nothing can be bought in the app, not even in a test |
| 4 | Give the game an address of its own | A domain added to Cloudflare, then on the server: `paracosm site play.example.com` | An hour, most of it waiting for the domain |

Two accounts take a minute each and can be made when you reach them: Expo (the build
command takes you there) and RevenueCat, the purchase provider (revenuecat.com).

## Stage 1. The app on your own phone

About an hour. No purchases yet.

**1. Build it.** On any machine with a terminal (the game's server will do), paste one
line, with your game's address in place of the one here:

```sh
curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/app/ios.sh | bash -s -- https://play.example.com
```

It asks you three things, each once:

- **The app's own id at Apple.** One line that is yours for good and that nobody sees,
  shaped like a web address backwards: `com.yourname.paracosm`.
- **Your Expo sign-in.** Expo builds the app on its own machines, so no Mac is needed. An
  account is free.
- **Your Apple sign-in**, asked by Expo's tool, with the code Apple sends your phone.
  When it offers to make the app's signing keys and its notifications key, say yes to
  each. It keeps them for you.

Then it builds for about a quarter of an hour, and sends the build to TestFlight. Apple
emails you when it is ready, usually within the hour.

**2. Tell the game the app's id.** The command prints this line with your id in it. Run
it on the server:

```sh
paracosm set apple.bundle_id com.yourname.paracosm
```

**3. Install it.** On your iPhone, install TestFlight from the App Store, then open
Apple's email on the phone and tap its button.

**4. Let yourself in.** The app says it is opening by invitation. On the server:

```sh
paracosm invite new --note me
```

Paste the code it prints (it begins `inv-`) into the app's first screen.

**5. Make the app's account yours.** In Telegram, send `/link` to your bot. In the app:
More, Settings, "Join my Telegram account", and type the code. The app and your chat are
now one account, and the game knows the app's player is its maker.

**6. Go through the checklist**, sections 1 to 5:
[`iphone/CHECKLIST.md`](iphone/CHECKLIST.md).

## Stage 2. Buying, in Apple's test store

About an hour of forms, once step 3 of "Before anything" is Active. Nothing here costs
money: purchases in a TestFlight build are Apple's test purchases.

**1. Make the products at Apple.** Two plans, and the chronicle if you sell it:
[`iphone/PRODUCTS.md`](iphone/PRODUCTS.md) has every field.

**2. Set up the purchase provider.** At revenuecat.com, make an account and a project,
then, in the project:

| Where | Do |
| --- | --- |
| Apps, "New", App Store | Give it the app's name and the app's id from stage 1 |
| App Store Connect: Users and Access, Integrations, In-App Purchase | "Generate In-App Purchase Key". Download the file. It can be downloaded once. Copy the Issuer ID at the top of that page |
| Back at RevenueCat: your app, "In-app purchase key configuration" | Upload that file, paste the Issuer ID, save. It should say "Valid credentials" |
| Same page, "Apple Server to Server notification settings" | Tap "Apply in App Store Connect". This is what lets a refund reach the game |
| Same page | Leave "Track new purchases from server-to-server notifications" off |

**3. Give the game its keys.** On the server:

```sh
paracosm purchases on
```

It asks for two keys from RevenueCat's "API keys" page and tries each before saving
anything. Then it prints two values to paste into one form at RevenueCat (Integrations,
Webhooks). When that is saved, send a test event from that page and run
`paracosm purchases`: it says whether the game heard it.

**4. Put the plans on sale, and notifications on:**

```sh
paracosm switch apple_payments on
paracosm switch app_notifications on
```

**5. The checklist, sections 6 to 8.** When a plan bought on your phone showed in the
game, renewed, and ended when you cancelled it: `paracosm gates say sandbox_purchase yes`.

## Stage 3. Other people in the beta

```sh
paracosm gates beta
```

says what stands before this step. One of its lines is the drill, run on your own
server (ten minutes, on stand-in models, touching nothing of the game's):

```sh
paracosm drill --chats 200 --apps 50 --faults
```

Then, in App Store Connect, TestFlight:

| For | Do |
| --- | --- |
| People on your own Apple team | "Internal Testing": add them. They get the build at once |
| Anyone else (Founders, cold testers) | "External Testing": make a group, add each person's email, and fill in "Test Information". The first build goes through a short review by Apple: paste the notes from [`iphone/REVIEW-NOTES.md`](iphone/REVIEW-NOTES.md), with its invitation line |

For each tester, one invitation and one sentence:

```sh
paracosm invite new --note "<who it is for>"
```

> Install TestFlight, open the invitation Apple emailed you, and paste this on the app's
> first screen: inv-...

**Do not make a public TestFlight link.** A test build's purchases are free, and they
give what a real one would. That is right for people you chose, and for Apple's
reviewers, and wrong for strangers. If a build does get out:
`paracosm set apple.accept_sandbox false` stops test purchases counting, and must be set
back before the next review.

What they tell you arrives at `paracosm desk`. What they do is in `paracosm stats`.

## Stage 4. The App Store

```sh
paracosm gates launch
```

**1. The age signal.** In a few states the law has apps ask the phone its holder's age,
and the app does. If your first build was made with `--no-age-signal`, do this now: at
developer.apple.com, Certificates, Identifiers & Profiles, Identifiers, open the app,
tick "Declared Age Range", save; then build again with `--age-signal` on the end of the
line from stage 1. Then: `paracosm gates say age_signal yes`.

**2. Fill in the store page**, in App Store Connect. Each is a paste:

| Apple's page | From |
| --- | --- |
| The version's page: name, subtitle, description, keywords, addresses | [`iphone/LISTING.md`](iphone/LISTING.md) |
| Its screenshots | The pictures in [`iphone/screenshots/large`](iphone/screenshots/large) |
| App Information, Age Rating | [`iphone/AGE-RATING.md`](iphone/AGE-RATING.md) |
| App Privacy | [`iphone/PRIVACY-ANSWERS.md`](iphone/PRIVACY-ANSWERS.md) |
| The version's page, "In-App Purchases and Subscriptions" | Add the products you made |
| The version's page, "App Review Information" | [`iphone/REVIEW-NOTES.md`](iphone/REVIEW-NOTES.md) |
| Pricing and Availability | Free; United States |
| The version's page, "Version Release" | "Manually release this version" |

**3. Open the app, and submit.** Apple's reviewer is a stranger, so on the day you
submit either open the app to everyone, which is what the launch is:

```sh
paracosm switch app_devices on
```

or keep it closed until Apple has approved it, and give the reviewer the invitation line
in the review notes. Keep the game running either way. Then press "Add for Review" and
"Submit".

**4. When Apple approves it**, wait a day before you release: new products can take that
long to reach the store, and an app released before them shows no prices. Then press
"Release this version", and tell the site where the app is:

```sh
paracosm set api.ios_url https://apps.apple.com/app/<the address Apple gives it>
paracosm gates say apple_approved yes
```

## The first day

One thing could not be tried before this day by anyone: a purchase with real money.
Until Apple has released an app, nothing in it can be bought for real.

| Do | You should see |
| --- | --- |
| Install the app from the App Store and buy Resident with your own money | The app says Resident. `paracosm plans` lists it, with what it brought in. `paracosm purchases` says a notice was heard |
| Ask Apple for the money back: reportaproblem.apple.com | When Apple agrees (it can take two days), the plan ends in the game by itself and the app says so. This path, from Apple to the provider to the game, has never run for real |
| `paracosm doctor --live` and `paracosm stats` | Nothing failed, and the first strangers' stories |

## If something stops

| What you see | What it is, and what to do |
| --- | --- |
| The build stops, and its log says the provisioning profile "doesn't include the com.apple.developer.declared-age-range entitlement" | Expo's tool ticks most of what the app needs at Apple by itself, and not this. Either tick "Declared Age Range" for the app at Apple (stage 4, step 1) and run the line again, or add `--no-age-signal` to it for now |
| The build stops anywhere else | Paste what it printed last. Building again costs nothing but a quarter of an hour: Expo's free plan allows fifteen iPhone builds a month |
| The Plans screen shows no prices | Apple is not offering the products. In order of likelihood: the Paid Apps agreement is not Active yet; a product's id is not exactly the one in `PRODUCTS.md`; the app's id at RevenueCat is not the app's id; the products were made minutes ago (give it an hour) |
| A plan was bought and the app does not say so | `paracosm purchases`. If it says a notice was turned away, the value in RevenueCat's webhook form is not the one the game holds: `paracosm purchases on` shows it again |
| `paracosm doctor` says Apple's test purchases do not count | `paracosm set apple.accept_sandbox true`. Apple's reviewers buy that way |
| A notification never arrives | `docs/launch/INCIDENTS.md`, "Notifications do not arrive on a phone" |
| Apple sends the app back | Its message quotes a guideline. Most are answered by a line of `REVIEW-NOTES.md`. Paste the message before changing anything |

## What it costs to keep

| | |
| --- | --- |
| Apple Developer Program | $99 a year |
| Expo | Free for fifteen iPhone builds a month. One build is one release |
| RevenueCat | Free until the app takes $2,500 in a month, then 1% of what it takes |
| Apple's share of each sale | 30%, or 15% once you have joined its Small Business Program (one form, in App Store Connect, Business) |
