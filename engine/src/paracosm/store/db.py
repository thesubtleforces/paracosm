"""The shared database: accounts, grants, ledgers, events, the inbox and jobs.

Nothing about a story lives here. Play lives in each table's own folder
(see ``store/tables.py``), so one table's data cannot be reached from another's.

Ledgers hold a pseudonymous player id and are append-only. Deleting a player removes the
rows that tie that id to a person, never the ledger.
"""

from __future__ import annotations

from pathlib import Path

from paracosm.store.sqlite_util import Database, append_only

_V1 = f"""
CREATE TABLE players (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',          -- active | restricted | blocked
    age_confirmed_at REAL,
    terms_version TEXT,
    rating_pref TEXT NOT NULL DEFAULT 'PG-13',
    display_name TEXT,
    source TEXT,                                    -- start code that brought them in
    notes_opt_in INTEGER NOT NULL DEFAULT 0,
    stories_finished INTEGER NOT NULL DEFAULT 0,
    deleted_at REAL
);

CREATE TABLE identities (
    platform TEXT NOT NULL,                         -- telegram | apple | device
    external_id TEXT NOT NULL,
    player_id TEXT NOT NULL REFERENCES players(id),
    linked_at REAL NOT NULL,
    PRIMARY KEY (platform, external_id)
);
CREATE INDEX identities_player ON identities(player_id);

CREATE TABLE game_tables (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,                         -- telegram | app
    external_id TEXT NOT NULL,                      -- the platform's own id for the chat
    kind TEXT NOT NULL,                             -- private | group | app
    host_player_id TEXT,
    created_at REAL NOT NULL,
    UNIQUE (platform, external_id)
);

CREATE TABLE allowlist (
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,                      -- a user id or a chat id
    note TEXT,
    added_at REAL NOT NULL,
    PRIMARY KEY (platform, external_id)
);

CREATE TABLE grants (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    kind TEXT NOT NULL,                             -- plan:resident, founder, daypass, comp...
    source TEXT NOT NULL,                           -- stars | apple | founder | gift | comp
    starts_at REAL NOT NULL,
    expires_at REAL,
    meta TEXT NOT NULL DEFAULT '{{}}',
    created_at REAL NOT NULL,
    revoked_at REAL
);
CREATE INDEX grants_player ON grants(player_id);

CREATE TABLE usage_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    budget TEXT NOT NULL,                           -- named spending line
    kind TEXT NOT NULL,                             -- llm | image | video | voice | walk | manual
    player_id TEXT,
    table_id TEXT,
    turn_id TEXT,
    role TEXT,
    model TEXT,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    tokens_cached INTEGER NOT NULL DEFAULT 0,
    tokens_reasoning INTEGER NOT NULL DEFAULT 0,
    units REAL NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL,
    bundled INTEGER NOT NULL DEFAULT 0,             -- 1 when drawn from bundled credit, not cash
    latency_ms INTEGER,
    ok INTEGER NOT NULL DEFAULT 1,
    note TEXT,
    idem TEXT UNIQUE                                -- replay-safe key; NULL for one-off rows
);
CREATE INDEX usage_budget ON usage_ledger(budget, ts);
CREATE INDEX usage_player ON usage_ledger(player_id, ts);
{append_only("usage_ledger")}

CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    name TEXT NOT NULL,
    player_id TEXT,
    table_id TEXT,
    props TEXT NOT NULL DEFAULT '{{}}',
    idem TEXT UNIQUE
);
CREATE INDEX events_name ON events(name, ts);
{append_only("events")}

-- Every update is written here before it is acknowledged to the platform, so a crash
-- between "received" and "answered" loses nothing and repeats nothing.
CREATE TABLE inbox (
    platform TEXT NOT NULL,
    update_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    received_at REAL NOT NULL,
    done_at REAL,
    PRIMARY KEY (platform, update_id)
);
CREATE INDEX inbox_pending ON inbox(done_at) WHERE done_at IS NULL;

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    table_id TEXT,
    payload TEXT NOT NULL DEFAULT '{{}}',
    status TEXT NOT NULL DEFAULT 'pending',         -- pending | running | done | failed
    priority INTEGER NOT NULL DEFAULT 5,
    run_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX jobs_due ON jobs(status, priority, run_at);

CREATE TABLE player_flags (
    player_id TEXT NOT NULL,
    flag TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (player_id, flag)
);

CREATE TABLE kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Version 2: the desk (what players tell the maker, and the maker's answers), and a marker
# that lets a closed account stay closed after its data has been deleted.
_V2 = """
CREATE TABLE desk_items (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    player_id TEXT,
    table_id TEXT,
    kind TEXT NOT NULL,                             -- feedback, rating, report, support...
    status TEXT NOT NULL DEFAULT 'open',            -- open | answered | closed
    text TEXT NOT NULL DEFAULT '',
    context TEXT NOT NULL DEFAULT '{}',
    tags TEXT NOT NULL DEFAULT '',
    due_at REAL,                                    -- answer by then (payment, safety)
    desk_ref TEXT                                   -- where the maker saw it, to match a reply
);
CREATE INDEX desk_open ON desk_items(status, created_at);
CREATE INDEX desk_player ON desk_items(player_id);

CREATE TABLE desk_replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES desk_items(id) ON DELETE CASCADE,
    ts REAL NOT NULL,
    author TEXT NOT NULL,                           -- maker | player
    text TEXT NOT NULL,
    delivered_at REAL
);
CREATE INDEX desk_undelivered ON desk_replies(delivered_at) WHERE delivered_at IS NULL;

-- When an account closed for breaking a rule is deleted, this is all that remains: a keyed
-- hash of the platform id, so that the same person starting again is still closed.
CREATE TABLE closed_identities (
    marker TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    closed_at REAL NOT NULL
);
"""

# Version 3: the waitlist. When the doors are open but full, newcomers wait in order.
_V3 = """
CREATE TABLE waitlist (
    player_id TEXT PRIMARY KEY,
    joined_at REAL NOT NULL,
    admitted_at REAL,
    notified_at REAL
);
CREATE INDEX waitlist_waiting ON waitlist(joined_at) WHERE admitted_at IS NULL;
"""

# Version 4: what the privacy policy promises to delete, and what a rights holder asks
# not to be used.
#
# Events stay append-only, with one door: a retention pass names a cutoff, and only rows
# older than it may go, in the same transaction that names it. The cost ledger has no door.
_V4 = """
CREATE TABLE retention_pass (
    cutoff REAL NOT NULL
);
DROP TRIGGER events_no_delete;
CREATE TRIGGER events_no_delete BEFORE DELETE ON events
WHEN NOT EXISTS (SELECT 1 FROM retention_pass WHERE OLD.ts < cutoff)
BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;

CREATE TABLE blocked_properties (
    name TEXT PRIMARY KEY,                          -- as the rights holder names it
    terms TEXT NOT NULL,                            -- JSON list of lower-case names to match
    note TEXT,
    added_at REAL NOT NULL
);
"""

# Version 5: invitations. A link that lets its holder in while the doors are closed.
_V5 = """
CREATE TABLE invites (
    code TEXT PRIMARY KEY,
    uses_left INTEGER NOT NULL,
    note TEXT,
    created_at REAL NOT NULL,
    revoked_at REAL
);
CREATE TABLE invite_uses (
    code TEXT NOT NULL,
    player_id TEXT NOT NULL,
    used_at REAL NOT NULL,
    PRIMARY KEY (code, player_id)
);
"""

# Version 6: money. What was ordered, what was paid, what renews, who was first, and what
# each player has used of what their plan allows.
#
# A payment is known by the platform's own charge id, so the same payment told to us twice
# (an update delivered again, or found again when the books are checked) is one row.
_V6 = """
CREATE TABLE orders (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    product TEXT NOT NULL,                          -- plan:resident, chronicle...
    platform TEXT NOT NULL,                         -- telegram | apple
    stars INTEGER NOT NULL,                         -- the price quoted when it was opened
    status TEXT NOT NULL DEFAULT 'open',            -- open | paid
    link TEXT,                                      -- where the buyer pays
    created_at REAL NOT NULL,
    paid_at REAL,
    charge_id TEXT
);
CREATE INDEX orders_player ON orders(player_id, created_at);

CREATE TABLE payments (
    charge_id TEXT PRIMARY KEY,                     -- the platform's id for the charge
    platform TEXT NOT NULL,
    player_id TEXT,                                 -- NULL when the payer is not known here
    external_user_id TEXT NOT NULL,                 -- who paid, on the platform (to refund)
    product TEXT NOT NULL,
    order_id TEXT,
    payload TEXT NOT NULL,
    stars INTEGER NOT NULL,
    usd_received REAL NOT NULL DEFAULT 0,           -- what it is worth to us, estimated
    paid_at REAL NOT NULL,
    kind TEXT NOT NULL,                             -- first | renewal | once
    expires_at REAL,                                -- for a plan: paid up to this moment
    found_by TEXT NOT NULL,                         -- update | reconcile
    refund_asked_at REAL,
    refund_reason TEXT,
    refunded_at REAL
);
CREATE INDEX payments_player ON payments(player_id, paid_at);
CREATE INDEX payments_time ON payments(paid_at);

CREATE TABLE subscriptions (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    external_user_id TEXT NOT NULL,
    product TEXT NOT NULL,                          -- plan:resident
    payload TEXT NOT NULL,                          -- how the platform names it to us
    stars INTEGER NOT NULL,                         -- its price, kept for as long as it renews
    status TEXT NOT NULL,                  -- active | cancelled | failed | ended | refunded
    started_at REAL NOT NULL,
    expires_at REAL NOT NULL,                       -- paid up to this moment
    credit_days INTEGER NOT NULL DEFAULT 0,         -- days owed after an outage
    first_charge_id TEXT NOT NULL,
    last_charge_id TEXT NOT NULL,
    grant_id TEXT NOT NULL,
    change_to TEXT,                                 -- a smaller plan chosen for when this ends
    stop_asked_at REAL,                             -- we asked the platform to stop renewing it
    reminded_for REAL,                              -- the expiry a renewal reminder was sent for
    updated_at REAL NOT NULL,
    UNIQUE (platform, external_user_id, payload)
);
CREATE INDEX subscriptions_player ON subscriptions(player_id);
CREATE INDEX subscriptions_live ON subscriptions(status, expires_at);

CREATE TABLE founders (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,                           -- pilot | payer
    prices TEXT NOT NULL DEFAULT '{}',              -- the price list on the day, kept for them
    joined_at REAL NOT NULL,
    lock_lost_at REAL                               -- their plan lapsed: the kept prices ended
);

-- What each player has used. One row per use, keyed so that a turn replayed after a crash
-- is counted once.
CREATE TABLE allowance_use (
    idem TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    what TEXT NOT NULL,                             -- turns, builds, stories, tables, pictures...
    n INTEGER NOT NULL DEFAULT 1,
    at REAL NOT NULL
);
CREATE INDEX allowance_player ON allowance_use(player_id, what, at);

-- Things bought one at a time and not used yet: a chronicle, a walk inside a scene.
CREATE TABLE credits (
    id TEXT PRIMARY KEY,                            -- the charge that bought it
    player_id TEXT NOT NULL,
    what TEXT NOT NULL,
    created_at REAL NOT NULL,
    used_at REAL,
    used_for TEXT,
    revoked_at REAL
);
CREATE INDEX credits_player ON credits(player_id, what);
"""

# Pictures, clips and voice: one row for each piece asked for. It is what makes a job that
# runs twice pay once and send once, and what remembers a character's portrait.
_V7 = """
CREATE TABLE media (
    id TEXT PRIMARY KEY,                            -- the job that makes it
    table_id TEXT,
    campaign_id TEXT,
    seq INTEGER,                                    -- the turn it belongs to
    -- picture | consistent | key_art | portrait | clip | voice | starter
    kind TEXT NOT NULL,
    status TEXT NOT NULL,                           -- made | sent | skipped | failed
    url TEXT,                                       -- where the vendor keeps it, until it expires
    handle TEXT,                                    -- what the platform calls it once sent
    cost_usd REAL NOT NULL DEFAULT 0,
    detail TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX media_campaign ON media (campaign_id, kind, created_at);
CREATE INDEX media_created ON media (created_at);
"""

# The board (what is being worked on, what players asked for, what was decided against),
# the news (the dev log inside the game), and the monthly world jam.
_V8 = """
CREATE TABLE board_items (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,                           -- now | next | considering | shipped | declined
    reason TEXT,                                    -- why not, or what shipped
    pick INTEGER NOT NULL DEFAULT 0,                -- may be put to the Founders' Pick
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    shipped_at REAL
);
CREATE TABLE board_voices (
    item_id TEXT NOT NULL REFERENCES board_items(id) ON DELETE CASCADE,
    player_id TEXT NOT NULL,
    kind TEXT NOT NULL,                             -- asked | vote | pick
    credit INTEGER NOT NULL DEFAULT 0,              -- may be named when it ships
    created_at REAL NOT NULL,
    PRIMARY KEY (item_id, player_id, kind)
);
CREATE INDEX board_voices_player ON board_voices (player_id);
CREATE TABLE news (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,                             -- post | shipped | note
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    published_at REAL                               -- when it went out beyond the game
);
CREATE INDEX news_created ON news (created_at);
CREATE TABLE jam_entries (
    id TEXT PRIMARY KEY,
    month TEXT NOT NULL,                            -- 2027-01
    player_id TEXT NOT NULL,
    title TEXT NOT NULL,
    pitch TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (month, player_id)
);
CREATE TABLE jam_votes (
    entry_id TEXT NOT NULL REFERENCES jam_entries(id) ON DELETE CASCADE,
    player_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (entry_id, player_id)
);
"""

# What a finished story leaves behind: a stamp in the player's passport, a keepsake for
# the next story, and the start code on the card they can pass to a friend.
_V9 = """
CREATE TABLE stamps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id TEXT NOT NULL,
    world_id TEXT NOT NULL,                         -- a starter world's id, or custom-...
    title TEXT NOT NULL,
    ending_id TEXT NOT NULL DEFAULT '',
    ending_title TEXT NOT NULL DEFAULT '',
    endings_total INTEGER NOT NULL DEFAULT 0,       -- how many ways that story could end
    keepsake TEXT NOT NULL DEFAULT '',
    turns INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX stamps_player ON stamps (player_id, created_at);
CREATE TABLE shares (
    code TEXT PRIMARY KEY,                          -- the start code on a share card
    player_id TEXT,                                 -- whose card it is
    world_id TEXT NOT NULL,                         -- the story it invites to
    created_at REAL NOT NULL
);
CREATE INDEX shares_player ON shares (player_id, world_id);
"""

# The Daily: a chapter a day that everyone plays alone and compares. A chapter is written
# and approved ahead of time; a day is one chapter's turn on the calendar; a play is one
# player's go at it, and which of its endings they reached.
_V10 = """
CREATE TABLE dailies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    serial TEXT NOT NULL,                           -- the serial this chapter belongs to
    chapter INTEGER NOT NULL,                       -- its place in the serial, from 1
    world TEXT NOT NULL,                            -- the chapter as a world
    spine TEXT NOT NULL,                            -- its plan, with its endings
    previously TEXT NOT NULL DEFAULT '{}',          -- a line for each way the last one ended
    status TEXT NOT NULL DEFAULT 'draft',           -- draft | approved | retired
    created_at REAL NOT NULL,
    UNIQUE (serial, chapter)
);
CREATE TABLE daily_days (
    day TEXT PRIMARY KEY,                           -- YYYY-MM-DD, UTC
    daily_id INTEGER NOT NULL,
    rerun INTEGER NOT NULL DEFAULT 0,               -- 1 when this chapter has run before
    canon TEXT,                                     -- the ending most reached, once it is over
    closed_at REAL
);
CREATE TABLE daily_plays (
    day TEXT NOT NULL,
    player_id TEXT NOT NULL,
    ending_id TEXT,                                 -- NULL until they finish
    started_at REAL NOT NULL,
    finished_at REAL,
    PRIMARY KEY (day, player_id)
);
"""

# The app: who is signed in, and the codes that join an app account to a Telegram one. A
# token is kept only as its hash, so a copy of this file signs nobody in.
_V11 = """
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    platform TEXT NOT NULL,                         -- app | telegram: how they signed in
    external_id TEXT NOT NULL,                      -- the device, or the Telegram user
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    last_seen REAL NOT NULL
);
CREATE INDEX sessions_player ON sessions (player_id);
CREATE TABLE link_codes (
    code_hash TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,                        -- the account the code was given to
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    used_at REAL
);
"""

# What a chapter of the Daily was written from, so that a week of premises knows which of
# them are written already, and a chapter can be written again from the same one.
_V12 = """
ALTER TABLE dailies ADD COLUMN premise TEXT NOT NULL DEFAULT '';
"""

# Notices from a store's purchase provider that have been heard. A notice is sent at least
# once, and sometimes again: its own id is what makes it count once.
_V13 = """
CREATE TABLE store_notices (
    id TEXT PRIMARY KEY,                            -- the provider's id for the notice
    kind TEXT NOT NULL,                             -- INITIAL_PURCHASE, RENEWAL, ...
    received_at REAL NOT NULL
);
"""

# Notifications on a phone. An address is what the phone's maker hands an install that has
# said yes to notifications: it reaches that install and nothing else. A ticket is the
# push service's word that it took a notification; whether the phone's maker took it too
# is asked a little later, which is how an address that has gone dead is found.
_V14 = """
CREATE TABLE push_addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT NOT NULL UNIQUE,                     -- the address itself
    player_id TEXT NOT NULL,
    install TEXT NOT NULL,                          -- the install it belongs to
    created_at REAL NOT NULL,
    seen_at REAL NOT NULL                           -- when the app last said it still holds
);
CREATE INDEX push_addresses_player ON push_addresses (player_id);
CREATE INDEX push_addresses_install ON push_addresses (install);
CREATE TABLE push_tickets (
    id TEXT PRIMARY KEY,                            -- the push service's id for one send
    address_id INTEGER NOT NULL,
    sent_at REAL NOT NULL
);
"""

# Scenes a player steps into (media/walk.py). One row is one scene made for one finished
# story and one buyer. What opens it is never kept: only the hash of a pass that is good
# for one opening, and the hash of the token its page then holds. ``seconds`` and
# ``cost_usd`` are the vendor's own count, every try of it added up.
_V15 = """
CREATE TABLE walks (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,                        -- whose scene it is
    table_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,                      -- the story it is a scene of
    means TEXT NOT NULL,                            -- plan | credit | maker
    status TEXT NOT NULL,                           -- building | ready | entered | live |
                                                    -- done | failed | expired
    cap_seconds INTEGER NOT NULL,                   -- how long it may play
    tries INTEGER NOT NULL DEFAULT 0,               -- scenes started at the vendor for it
    pass_hash TEXT,                                 -- of a pass not yet used
    pass_expires REAL,
    page_hash TEXT,                                 -- of the token its page holds
    page_seen REAL,                                 -- when its page last said it was there
    page_live REAL,                                 -- when its page said the scene was playing
    waiting_since REAL,                             -- in the line since
    session_id TEXT,                                -- the vendor's name for the running scene
    session_made REAL,
    token TEXT,                                     -- the page's way to that one scene
    live_at REAL,                                   -- when the vendor showed it playing
    ends_at REAL,                                   -- when it is to be ended
    seconds REAL NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    ended_reason TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX walks_player ON walks (player_id, created_at);
CREATE INDEX walks_story ON walks (table_id, campaign_id);
CREATE INDEX walks_status ON walks (status);
CREATE UNIQUE INDEX walks_pass ON walks (pass_hash) WHERE pass_hash IS NOT NULL;
CREATE UNIQUE INDEX walks_page ON walks (page_hash) WHERE page_hash IS NOT NULL;
-- Every scene the game has started at the vendor, a walk or a clip, by the vendor's own
-- name for it: what the vendor's count for a day is set beside.
CREATE TABLE vendor_runs (
    session_id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    what TEXT NOT NULL,                             -- walk | clip | test
    walk_id TEXT,
    made_at REAL NOT NULL,
    seconds REAL NOT NULL DEFAULT 0,                -- by the vendor's record, once it is over
    cost_usd REAL NOT NULL DEFAULT 0,
    closed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX vendor_runs_made ON vendor_runs (made_at);
"""

# How far a scene got, so that one which never played can be placed: what its page last
# said of itself (a step from a fixed list, and the vendor's own short code for what
# stopped it there), and how the vendor had the scene when the game ended it.
_V16 = """
ALTER TABLE walks ADD COLUMN page_step TEXT;
ALTER TABLE walks ADD COLUMN page_why TEXT;
ALTER TABLE walks ADD COLUMN vendor_state TEXT;
"""

# Where a scene's page was opened, when that was a browser inside another app (a link
# tapped in a chat): one of two words, said by the page. A scene's line to its maker then
# says so, which is how it is learned where scenes play and where they do not.
_V17 = """
ALTER TABLE walks ADD COLUMN page_in TEXT;
"""

# A hero of a player's own, made from a sentence they wrote: one each, kept until they
# describe another, ask for it to be forgotten or delete their account. ``day`` and
# ``made_today`` count how many they have had made today.
_V18 = """
CREATE TABLE heroes (
    player_id TEXT PRIMARY KEY,
    hero TEXT NOT NULL,
    sentence TEXT NOT NULL,
    made_at REAL NOT NULL,
    day TEXT NOT NULL DEFAULT '',
    made_today INTEGER NOT NULL DEFAULT 0
);
"""

# A hero of the player's own has a face, where their plan draws faces: '' for none,
# 'coming' while it is being drawn, and then the name of the picture kept for it.
_V19 = """
ALTER TABLE heroes ADD COLUMN face TEXT NOT NULL DEFAULT '';
"""

# What a scene's buttons did, as its page counted it: what its world listed, what was
# pressed and how often, and what the model would not take. One fixed form, checked where
# it is written (DID_RE in media/walk.py), so that a button that does nothing can be seen
# from here, where a world's picture never is.
_V20 = """
ALTER TABLE walks ADD COLUMN page_did TEXT;
"""

# A scene knows which model it was made for (none: the one the game runs scenes on), so
# that the maker can try the other kind while stories keep theirs. And a directed scene
# keeps which of its acts was tapped, and when: the first one told is the one that stands.
_V21 = """
ALTER TABLE walks ADD COLUMN model TEXT;
ALTER TABLE walks ADD COLUMN deed INTEGER;
ALTER TABLE walks ADD COLUMN deed_at REAL;
"""

# A scene made at a story's last decision knows which turn put that decision: its acts
# are that turn's choices, and a tap in it is an answer to that turn and to no other.
_V22 = """
ALTER TABLE walks ADD COLUMN seq INTEGER;
"""

# What the decision put, when a scene was asked for at it: each choice's key and the
# tracked choice it settles. It is how the same decision, put again as a new turn, is told
# from another one.
_V23 = """
ALTER TABLE walks ADD COLUMN put TEXT;
"""

# A place the vendor built for a scene is kept there, and can be opened again. A scene
# knows what its place is known by here (the model, the words and the picture it is built
# from), and whether the start it is on opened a place kept from an earlier one.
_V24 = """
ALTER TABLE walks ADD COLUMN place_key TEXT;
ALTER TABLE walks ADD COLUMN place_kept INTEGER;
"""

# A clip of a directed scene's act, recorded by its player's browser and handed over once:
# what became of it (sent to their chat, not sent, or not a clip), and what it was.
_V25 = """
ALTER TABLE walks ADD COLUMN clip TEXT;
"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, _V1), (2, _V2), (3, _V3), (4, _V4), (5, _V5), (6, _V6), (7, _V7), (8, _V8), (9, _V9),
    (10, _V10), (11, _V11), (12, _V12), (13, _V13), (14, _V14), (15, _V15), (16, _V16),
    (17, _V17), (18, _V18), (19, _V19), (20, _V20), (21, _V21), (22, _V22), (23, _V23),
    (24, _V24), (25, _V25),
]  # fmt: skip


class MainDB(Database):
    def __init__(self, path: Path) -> None:
        super().__init__(path, MIGRATIONS)

    @classmethod
    def at_home(cls, home: Path) -> MainDB:
        return cls(Path(home) / "main.db")

    def kv_get(self, key: str, default: str | None = None) -> str | None:
        value = self.scalar("SELECT value FROM kv WHERE key = ?", (key,))
        return default if value is None else str(value)

    def kv_set(self, key: str, value: str) -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
