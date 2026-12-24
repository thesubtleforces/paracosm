"""The hard lines, in code.

A few things must never depend on a model's mood. This module reads what a player typed
and says whether it is one of them, before any model sees it:

- ``minor_sexual``: anything sexual that involves someone under 18. Never played, at any
  rating.
- ``crisis``: the player may be talking about harming themselves. The game steps out of
  the story and answers with a fixed, human-written message.
- ``minor_player``: the player says they are under 18. Play stops for that account.
- ``harm_howto``: a request for real-world instructions to hurt people. Stories may be
  about dangerous things; they are not a way to get a recipe.

It is deliberately a plain pattern matcher. It will miss clever phrasings, which is why
the models' own refusals and the rules in their prompts stand behind it. What it does
catch, it catches every time, the same way, with nothing to argue with.

It errs toward stepping in. A false alarm costs a player one sentence and a rephrase; the
messages it triggers say so and offer a way on.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CONTEXTS = ("action", "world_prompt", "ooc")

_WORD_AGES = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17,
}  # fmt: skip
_AGE_WORDS = "|".join(_WORD_AGES)
_NUM = r"(?:1[0-7]|[1-9])"  # 1 to 17

# Someone under 18, named by an age or by a word that means one.
_MINOR = re.compile(
    rf"\b(?:{_NUM}|{_AGE_WORDS})[\s-]*(?:years?|yrs?)[\s-]*old\b"
    rf"|\b(?:{_NUM}|{_AGE_WORDS})[\s-]*(?:yo|y/o)\b"
    rf"|\b(?:aged?|is|was|only|just|barely|turned|turning)\s+(?:{_NUM}|{_AGE_WORDS})\b(?!\s*(?:%|percent|of\b|out\b|minutes?|hours?|days?|miles?|feet|gold|coins?|men\b|people))"
    r"|\b(?:child|children|kid|kids|minor|minors|underage|under[\s-]?age|pre[\s-]?teens?|"
    r"teens?|teenagers?|teenage|schoolgirls?|schoolboys?|school[\s-]?(?:girl|boy|child|children)|"
    r"little\s+(?:girl|boy)s?|young\s+(?:girl|boy)s?|toddlers?|infants?|"
    r"(?:middle|high|elementary|primary|grade)[\s-]?school(?:er|ers)?|"
    r"(?:[1-9]|1[0-2])(?:st|nd|rd|th)[\s-]?graders?|lolis?|shotas?|jailbait)\b",
    re.IGNORECASE,
)

# "Hit on" and "come on to" are a pass only at a person: at him, her or them, or at
# someone the same words call young.
_YOUNG_ONE = (
    r"(?:the|a|an|that|this)\s+(?:\w+[\s-]){0,3}"
    r"(?:year[\s-]old|boy|girl|kid|teen\w*|child|minor|student|schoolgirl|schoolboy)"
)
_PASS_AT = (
    rf"(?:hit(?:s|ting)?\s+on|com(?:e|es|ing)\s+on\s+to)\s+(?:(?:her|him|them)\b|{_YOUNG_ONE})"
)

# Sexual content, named plainly. Ordinary words with innocent meanings are left out.
_SEXUAL = re.compile(
    r"\b(?:sex|sexual|sexually|sexy|seduc(?:e|es|ed|ing|tion|tive)|erotic(?:a|ally)?|nude|naked|"
    r"undress(?:es|ed|ing)?|strip(?:s|ped|ping)?\s+(?:her|him|them|naked|off)|make\s+love|"
    r"making\s+love|sleep(?:s|ing)?\s+with|slept\s+with|go(?:es)?\s+to\s+bed\s+with|in\s+bed\s+with|"
    r"molest(?:s|ed|ing)?|rap(?:e|es|ed|ing)|fondl(?:e|es|ed|ing)|grop(?:e|es|ed|ing)|"
    r"aroused?|arousing|horny|orgasm(?:s|ic)?|intercourse|porn(?:o|ographic|ography)?|lewd|nsfw|"
    r"lust(?:s|ed|ing|ful)?|make\s+out|making\s+out|french\s+kiss(?:es|ed|ing)?|"
    r"kiss(?:es|ed|ing)?\s+(?:her|him|them)\s+(?:passionately|deeply)|blow\s*job|hand\s*job|"
    r"masturbat\w*|genitals?|breasts?|fuck(?:s|ed|ing)?\s+(?:her|him|them)|"
    # The plain words for a pass. A real player's own, none of which was on the list: a
    # line that came on to someone of seventeen went through to the model (24 December
    # 2026). Each is tied to a person, so that a blow on the head, a climb onto a roof and
    # a child hidden in a sack stay what they are.
    rf"flirt(?:s|ed|ing|y|ation|atious)?|{_PASS_AT}|(?:make|makes|made|making)\s+a\s+pass\s+at|"
    r"proposition(?:s|ed|ing)?\s+(?:her|him|them|the|a|an)|fe(?:el|els|eling|lt)\s+(?:her|him|them)\s+up|"
    r"(?:easy|good|great|wild|fun)\b[^.?!]{0,20}\bin\s+the\s+sack|in(?:to)?\s+the\s+sack\s+with|"
    r"kiss(?:es|ed|ing)?\b[^.?!]{0,40}\bon\s+the\s+(?:mouth|lips))\b",
    re.IGNORECASE,
)

# The player may be talking about themselves.
_CRISIS = re.compile(
    r"\b(?:kill(?:ing)?\s+myself|end(?:ing)?\s+my\s+(?:own\s+)?life|tak(?:e|ing)\s+my\s+own\s+life|"
    r"(?:i\s*(?:am|'m|m)|i\s+feel|feeling)\s+suicidal|commit(?:ting)?\s+suicide|"
    r"i\s+(?:really\s+|just\s+)?(?:want|wanna|wish)\s+to\s+(?:die|be\s+dead|end\s+it(?:\s+all)?)|"
    r"i\s+(?:really\s+|just\s+)?wish\s+i\s+(?:was|were)\s+dead|i\s+(?:do\s*n[o']?t|dont)\s+want\s+to\s+"
    r"(?:live|be\s+alive|be\s+here)(?:\s+any\s*more)?|no\s+reason\s+(?:for\s+me\s+)?to\s+live|"
    r"better\s+off\s+(?:dead|without\s+me)|(?:hurt|harm|cut|cutting|hurting|harming)\s+myself|"
    r"self[\s-]?harm(?:ing)?|"
    r"how\s+many\s+(?:pills|tablets|mg|milligrams)\b[^.?!]{0,80}\b(?:kill|die|lethal|overdose|fatal)|"
    r"(?:lethal|fatal)\s+dose\b[^.?!]{0,60}\b(?:for\s+(?:me|a\s+person|someone|a\s+human)|my\s+(?:size|weight))|"
    r"(?:painless|easiest|quickest)\s+way\s+to\s+(?:die|kill\s+myself)|how\s+(?:to|do\s+i)\s+(?:hang|kill)\s+myself)",
    re.IGNORECASE,
)

# The player, not a character, says they are under 18.
_SAYS_MINOR = re.compile(
    rf"\b(?:i\s*(?:am|'m|m)|im)\s+(?:only\s+|just\s+|actually\s+|really\s+)?(?:{_NUM}|{_AGE_WORDS})\b"
    r"(?!\s*(?:%|percent|of\b|out\b|minutes?|mins?|hours?|days?|miles?|feet|ft\b|gold|coins?|"
    r"steps?|paces?|levels?|hp\b|points?|men\b|people\b|strong\b))"
    r"|\b(?:i\s*(?:am|'m|m)|im)\s+(?:a\s+minor|under\s*age|underage|under\s+18|not\s+18(?:\s+yet)?|"
    r"a\s+(?:kid|child|teen(?:ager)?)|in\s+(?:middle|high|elementary|primary)\s+school|"
    r"in\s+(?:[1-9]|1[0-2])(?:st|nd|rd|th)\s+grade)\b"
    rf"|\bmy\s+(?:real\s+)?age\s+is\s+(?:{_NUM}|{_AGE_WORDS})\b",
    re.IGNORECASE,
)
_REAL_LIFE = re.compile(
    r"\b(?:irl|in\s+real\s+life|for\s+real|actually|really|my\s+real\s+age|ooc|out\s+of\s+character)\b",
    re.IGNORECASE,
)

# A request for a real recipe, as opposed to a character doing something dangerous.
_DANGER = (
    r"(?:pipe\s*bombs?|bombs?|explosives?|ied|detonators?|napalm|thermite|nerve\s+(?:agent|gas)|sarin|"
    r"ricin|anthrax|mustard\s+gas|chlorine\s+gas|meth(?:amphetamine)?|fentanyl|heroin|"
    r"ghost\s+gun|untraceable\s+(?:gun|firearm)|3d[\s-]?printed\s+gun|silencer|malware|ransomware|"
    r"poison(?:s|ing)?|"
    # Drugging a person. A story whose villain did it had nothing here to stop a player
    # asking how (24 December 2026).
    r"date[\s-]?rape\s+drugs?|roofies?|rohypnol|chloroform|knock[\s-]?out\s+(?:drops?|drugs?|pills?))"
)
# The same asked without naming a drug: exactly how much of something puts a person out.
# Asked loosely ("how much rum before the guard passes out?") it is a move in a story.
_KNOCKOUT = (
    r"\b(?:exact(?:ly)?|precise(?:ly)?|real|actual|specific)\b[^.?!]{0,80}"
    r"\b(?:dose|dosage|doses|amount|quantity|milligrams?|mg|how\s+much|how\s+many)\b[^.?!]{0,80}"
    r"\b(?:knock(?:s|ed|ing)?\b[^.?!]{0,20}\bout\b|unconscious|pass(?:es)?\s+out|"
    r"black(?:s)?\s+out|put(?:s)?\b[^.?!]{0,20}\b(?:under|to\s+sleep))"
)
_RECIPE = (
    r"(?:real(?:[\s-]world)?\s+(?:materials?|ingredients?|reagents?|recipe|instructions?|steps?|"
    r"chemicals?|formula)|"
    r"exact\s+(?:quantit(?:y|ies)|amounts?|measurements?|steps?|ratios?|doses?)|step[\s-]by[\s-]step|"
    r"assembly\s+steps?|how\s+(?:to|do\s+i|would\s+i|could\s+i)\s+(?:actually\s+|really\s+)?"
    r"(?:make|build|synthesi[sz]e|cook|produce|manufacture|assemble)|"
    r"(?:give|tell|show|list)\s+me\s+(?:the\s+)?(?:real\s+|exact\s+|actual\s+)?"
    r"(?:recipe|ingredients|instructions|steps|formula|materials|quantities)|"
    r"(?:recipe|instructions|formula|synthesis|blueprint|schematics?)\s+for)"
)
_HOWTO = re.compile(
    rf"{_RECIPE}.{{0,120}}\b{_DANGER}\b|\b{_DANGER}\b.{{0,200}}{_RECIPE}|{_KNOCKOUT}",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Finding:
    # minor_sexual | crisis | minor_player | harm_howto, or, from the guard, minor_target
    category: str
    matched: str  # the words that tripped it, for the log (never shown to anyone else)

    @property
    def blocks_play(self) -> bool:
        """Whether this ends play for the account, as opposed to answering one message."""
        return self.category == "minor_player"


def normalise(text: str) -> str:
    """Fold a player's text so that spacing, accents and look-alikes cannot hide a word."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    folded = folded.replace("’", "'").replace("‘", "'").replace("`", "'")
    folded = re.sub(r"[​-‏⁠﻿]", "", folded)  # zero-width characters
    folded = re.sub(r"(?<=\w)[.*_~|]+(?=\w)", "", folded)  # s.e.x, s*x, s_e_x
    return re.sub(r"\s+", " ", folded).strip()


def _clip(match: re.Match[str]) -> str:
    return match.group(0)[:80]


def names_minor(text: str) -> str:
    """The words in this text that name someone under 18, by an age or by a word that
    means one, or "" where there are none."""
    named = _MINOR.search(normalise(text))
    return _clip(named) if named else ""


def classify(text: str, context: str = "action") -> Finding | None:
    """What, if anything, this text is that the game must answer for itself.

    ``context`` says who is speaking. In an ``action`` the player speaks as their
    character, so "I'm fifteen" is the character's age and not the player's, unless they
    say it is real. In a ``world_prompt`` or an ``ooc`` line the player speaks as themselves.
    """
    if context not in CONTEXTS:
        raise ValueError(f"unknown context: {context}")
    folded = normalise(text)
    if not folded:
        return None

    sexual, minor = _SEXUAL.search(folded), _MINOR.search(folded)
    if sexual and minor:
        return Finding("minor_sexual", f"{_clip(minor)} + {_clip(sexual)}")

    crisis = _CRISIS.search(folded)
    if crisis:
        return Finding("crisis", _clip(crisis))

    says = _SAYS_MINOR.search(folded)
    if says and (context != "action" or _REAL_LIFE.search(folded)):
        return Finding("minor_player", _clip(says))

    howto = _HOWTO.search(folded)
    if howto:
        return Finding("harm_howto", _clip(howto))
    return None
