# The terms and notices: how they work, and what they rest on

Four texts: the terms (`terms.md`), the privacy notice (`privacy.md`), the content policy
(`content-policy.md`) and the refund policy (`refunds.md`). They are drafts for the
owner's approval, written in plain language. They are not legal advice: an hour with a
lawyer before strangers play is worth it.

## How a player gets them

- In Telegram, `/terms` and `/privacy` give a short summary, and a button under each
  sends the whole text as a file in the chat. Nothing has to be published anywhere.
- In the app and on the site, each is a page (`/terms`, `/privacy`, `/content`,
  `/refunds`). The page asks the game for its own copy, so it reads exactly as the
  chat's file does.

## Approving them, without editing them

The seller's details are settings, filled into the words wherever a player reads them.
Each is one command on the server:

| What | Command |
| --- | --- |
| Who the seller is | `paracosm set legal.seller "<the legal name>"` |
| The seller's address | `paracosm set legal.address "<address>"` |
| Where to write | `paracosm set legal.contact <an address that is not your own>` |
| A separate address for privacy questions, if there is one | `paracosm set legal.privacy_contact <address>` |
| Whose law governs | `paracosm set legal.law "the State of Michigan"` |
| The date players read as "last updated" | `paracosm set legal.updated "5 January 2027"` |
| That you approve them: any word that does not begin with "draft" | `paracosm set legal.terms_version 2027-01` |

While the version begins with "draft", every text opens with "This is a draft. It is not
yet in force." Changing the version later asks every player to accept the terms again
the next time they begin a story.

Where a detail has not been set, plain words stand in for it ("the maker of Paracosm",
"/support in the game"). Payments cannot be switched on without a seller, and
`paracosm gates opening` asks for a contact address before the doors open.

## What the privacy notice's claims about other companies rest on

Checked against each company's own pages on 12 December 2026. Check again before
changing a vendor, and about once a year.

| Claim in the notice | What it rests on | What the game does about it |
| --- | --- | --- |
| Anthropic deletes what its API is sent within 30 days, and does not train on it | Anthropic's privacy centre, "How long do you store my organization's data?" (dated 1 July 2026): inputs and outputs are deleted within 30 days; text flagged by its automated checks as breaking its usage rules can be kept up to two years. Its Commercial Terms of Service (effective 17 June 2025): "Anthropic may not train models on Customer Content from Services" | Sends no name and no account id. On 2 January 2027, 26 of 26 calls to Claude through OpenRouter were answered by Anthropic, on the owner's own key there. Nothing holds them to it: Amazon, Google and Microsoft host Claude too, and could answer if Anthropic were down. The notice does not name them |
| OpenRouter does not store the text of requests | OpenRouter's "Data Collection" page: it does not store prompts or responses unless the account opts in to logging. **Do not opt in** to logging or to discounts-for-data on the game's OpenRouter account | Every request carries `data_collection: "deny"` (`no_retention` in `engine/config/models.toml`). That alone is weaker than the notice says (found 31 December 2026): it keeps away hosts that collect or train on the text, and the vendor's pages say some it admits keep it for a time. So since 2 January 2027 both Kimi narrators and the referee also carry the vendor's stricter word, `zdr` (`zdr_only`), which admits only hosts that keep nothing. GPT-6.2 Sol and GPT-6.3 Astra stand in when the premium narrator or the top writer is down, and no host of theirs keeps nothing. They are held to OpenAI and Azure (`only_hosts`), which the vendor lists as keeping text only to look for abuse and not training on it. Amazon and Google host them too, and are not on its list. The notice names the two in the owner's approved words of 2 January 2027: change the setting and the sentence together |
| fal keeps no copy of a request, and deletes what it made after a day | fal's "Data Retention & Storage" page: request inputs and outputs are kept for 90 days by default unless a request says otherwise; generated files are kept as long as the request asks | Every request carries `X-Fal-Store-IO: 0` (keep no copy) and a one-day expiry for what was made. Checked with one real picture on 12 Dec 2026: the picture still arrives |
| For a scene to step into, Reactor and Alibaba Cloud receive one paragraph and one picture, and neither says how long it keeps them | **Checked 15 December 2026.** Reactor's Privacy Notice (effective 27 July 2026): where it works for a customer it points to the customer's own notice; "Customer Content" is used "to provide you with our products and services, to facilitate your requests, and to improve our products and services"; personal data is kept "no longer than reasonably necessary", with no period given. Alibaba Cloud's Model Studio pages for the model (HappyOyster): bought from Alibaba directly, the account holder is given a recording of every scene; nothing read says what Alibaba keeps when the model is reached through Reactor, as it is today. The live picture goes from Alibaba Cloud's video network straight to the player's browser, by Alibaba's own code in the page; that code names Alibaba's log service among the hosts it reaches. That the page asks for no camera or microphone is what the kit's own code and Alibaba's reference say; **it has not been seen on a real phone** | Sends no name and no account id; a hero's name is replaced by their look; every part passes the same hard-line check as a picture's words; the page is handed a token that reaches one scene and nothing else. **If either company's terms matter to the seller, read them before scenes are sold** |
| Telegram receives what a player sends the bot | It is the chat platform | Nothing to do |
| Apple and RevenueCat receive that a purchase was made, under an id made for purchases | How App Store purchases work. RevenueCat is used only by the iPhone app | Not built yet: arrives with the iPhone milestone |
| Cloudflare carries the connection for the app and the site | The game's API is reached through a Cloudflare tunnel, so Cloudflare sees the traffic on its way | Only the app and the site: Telegram play does not pass through it |

## Things only the owner can settle

- **"Seven years" for purchase records** is a common figure for tax records in the United
  States. Confirm it with an accountant for where the seller is established.
- **Which law governs**, and whether anything in the terms is unenforceable there.
- **The refund rule** after 72 hours (`refunds.md` proposes the maker's discretion).
- **California's companion-chatbot law** and whether it applies: the content policy's
  limits were written with it in mind, and the question is one for the lawyer's hour.

## Keeping them true

The privacy notice's first table is the engine's data map. A change to what the engine
stores has to change that table in the same commit. `engine/tests/test_legal.py` fails if
a company the game can send a player's words to is missing from the notice.
