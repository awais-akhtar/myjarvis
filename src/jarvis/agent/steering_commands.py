"""Short spoken steering: scrolling, "the second one", "play this", "open my netflix tab".

Every pattern must match the whole sentence. The loose verbs (select, play, click on) give way to any older command
that already understands the sentence.
"""
import re
import threading

from ..models.types import Call

_PREFIX = re.compile(r"^(?:(?:okay|ok|and|then|now|please|oh|so|jarvis)\b[,.!\s]*|right\s*[,.!]\s*)+", re.I)
_NO = re.compile(r"^(?:no|nope|not that one)\b[,.!\s]*", re.I)
_SCROLL_WORDS = {"scroll", "scrolling", "up", "down", "left", "right", "a", "little", "bit", "just", "slightly",
                 "slowly", "slow", "not", "so", "too", "fast", "lot", "more", "again", "tiny", "much", "way", "far",
                 "some", "only", "please", "stop", "keep", "going"}
_SMALL = re.compile(r"\b(?:little|bit|slightly|slowly|slow|tiny|not (?:so|too) (?:fast|much|far))\b")
_BIG = re.compile(r"\b(?:a lot|way|far|much)\b")
_ORDINAL = r"(first|second|third|fourth|fifth|last)"
_EDGE = r"(right|left|top|bottom)"
_VERB = r"(?:(?:click|select|play|open|choose|pick)(?: on)? )?"
_NOUN = r"(?:one|movie|film|show|video|result|profile|thing)"
_PICKS = tuple(re.compile(p, re.I) for p in (
    rf"{_VERB}(?:the )?{_ORDINAL} {_NOUN}",
    rf"{_VERB}(?:the )?{_EDGE}(?:[ -](?:hand )?side)? one",
    rf"{_VERB}(?:the )?one (?:on|at) (?:the )?{_EDGE}(?: side)?",
    rf"{_VERB}(?:the )?(other|next) {_NOUN}"))
_THIS = re.compile(r"(?:(click|select|open|choose|pick)(?: on)? (?:this|that)(?: (?:one|movie|film|show|video|thing))?|"
                   r"(play) (?:it|(?:this|that)(?: (?:one|movie|film|show))?)|this one)", re.I)
_MY_PROFILE_IS = re.compile(r"(?:remember (?:that )?)?my profile(?: name)? is (?:called )?([\w .'-]{1,40})", re.I)
_PROFILE = re.compile(r"(?:select|choose|pick|click on|open) (?:(my)(?: own)? profile|(?:the )?profile "
                      r"(?:named |called )?([\w .'-]{1,40})|(?:the )?([\w'-]{1,30}(?: [\w'-]{1,30})?) profile)", re.I)
_URL = re.compile(r"type (?:in )?(?:the )?(?:url (?:of|for) ([\w .-]{1,60})|([\w .-]{1,60}?)(?:'s)? (?:url|web address)"
                  r"|([\w-]+(?: ?dot ?[\w-]+)* dot (?:com|org|net|io|co|uk|pk|tv|ai)))", re.I)
_ENTER = re.compile(r"(?:(search it|search that|go|hit go)|(?:press|hit) enter)", re.I)
_PAGE_TAB = re.compile(r"(?:go (?:in|into|on)|click(?: on)?) (?:the )?([\w &'+-]{1,30}?) (?:tab|section)", re.I)
_TAB = re.compile(r"(?:open|switch to|go to|show me) (my |our |the )?([\w &'+.-]{1,30}?) tab", re.I)
_NOT_TABS = re.compile(r"(?:up )?(?:(?:a|an|the|another) )?(?:a|an|the|this|that|new|next|previous|last|first|second|"
                       r"third|other|closed|incognito|private|current|same|another|up|\d+)", re.I)
_OUR = re.compile(r"(?:(?:open|switch to|go to|show me) our|(?:go |come )?back (?:to|in|into) (?:our|my|the)?) ?"
                  r"([\w .+#-]{2,30}?)", re.I)
_NOT_PROGRAMS = re.compile(r"(?:(?:a|an|some|one)\b.*|it|this|that|.*\b(?:folder|page|tab|top|bottom|start|"
                           r"beginning|end|line|screen|work|sleep|me|us|you|time|normal|business|school|bed|home|"
                           r"minute|moment|second|basics|topic|point))", re.I)
_SELECT = re.compile(r"(?:select|play|(?:choose|pick)(?! (?:a|an) )|click on(?= the | [\w'-]+ [\w'-]+)|"
                     r"click(?= the [\w '-]+ (?:movie|show|video|thumbnail)$)) "
                     r"(.{1,60})", re.I)
# Words that belong to typing, editing, players and settings, not to something on the page to be clicked
_NOT_WORDS = re.compile(r"\b(?:all|everything|line|lines|word|words|sentence|paragraph|text|music|song|songs|sound|"
                        r"recording|macro|it|this|that|next|previous|something|youtube|number|file|folder)\b", re.I)
_GENRE = re.compile(r"^(?:the )?(?:(?:movie|film) )?(?:genre|category)\b[,:]?\s*(?:(?:like|called|of)\s+)?", re.I)
_busy = threading.local()


def _call(tool, **arguments):
    return Call("direct", tool, arguments)


def _claimed_elsewhere(text: str) -> bool:
    """Whether an older command already understands the sentence."""
    from .commands import key_phrase, match_command, match_front_command
    _busy.on = True  # match_command may itself ask match_steering first
    try:
        older = match_command(text)
        if older and older.name == "control_action" and text.lower().startswith("click on "):
            older = None  # a click by words on screen also remembers the neighbours, for "the second one"
        front = match_front_command(text, 0)
        if front and front.name == "control_action" and text.lower().startswith("click on "):
            front = None
        return bool(key_phrase(text) or older or front)
    finally:
        _busy.on = False


_VAGUE = re.compile(r"select (?:the|a|an|that) (?!(?:movie|show|genre|video)\b)(?![\w' -]* (?:tab|movie|profile)$)"
                    r"[\w' -]+", re.I)


# Editing and moving about that people ask for in words rather than by naming the shortcut.
_KEYS = tuple((re.compile(pattern, re.I), key) for pattern, key in (
    (r"(?:delete|remove|erase) (?:the )?(?:last|previous) word", "ctrl+backspace"),
    (r"go up (?:one|a) (?:level|folder)|(?:go to )?(?:the )?parent folder", "alt+up"),
    (r"print (?:this|the) (?:page|document|file)|print (?:it|this)", "ctrl+p"),
    (r"make (?:the )?(?:text|font|page) (?:bigger|larger)", "ctrl+plus"),
    (r"make (?:the )?(?:text|font|page) smaller", "ctrl+minus"),
    (r"rewind(?: (?:a bit|(?:\d+|ten) seconds))?|skip back(?: (?:\d+|ten) seconds)?", "left"),
    (r"(?:fast )?forward(?: (?:a bit|(?:\d+|ten) seconds))?|skip (?:ahead|forward)(?: (?:\d+|ten) seconds)?", "right"),
    (r"(?:scroll|go) back(?: up)? to the top(?: of the page)?", "ctrl+home")))


_TABS = {word: f"ctrl+{n}" for n, word in enumerate(
    ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"], 1)} | {"last": "ctrl+9"}


def _scroll(text: str) -> Call | None:
    words = re.findall(r"[a-z]+", text.lower())
    if not words or set(words) - _SCROLL_WORDS:
        return None
    joined = " ".join(words)
    direction = next((w for w in words if w in {"up", "down", "left", "right"}), "")
    if "stop" in words:
        return _call("steer_scroll", direction="stop") if "scrolling" in words or "scroll" in words else None
    small, big = bool(_SMALL.search(joined)), bool(_BIG.search(joined))
    again = bool({"more", "again", "keep"} & set(words))
    scrolling = "scroll" in words or "scrolling" in words
    # A bare "again" repeats whatever was last done, which is not always a scroll; "more" alone still scrolls.
    keeps_going = bool({"more", "keep"} & set(words)) or ("again" in words and bool(direction))
    if not scrolling and not (small or keeps_going or (direction and big)):
        return None
    if not scrolling and direction in {"left", "right"}:
        return None  # "a bit to the right" is about the pointer
    size = "small" if small else "big" if big else "same" if again else "normal"
    return _call("steer_scroll", direction=direction, amount=size)


def match_steering(text: str) -> Call | None:
    if getattr(_busy, "on", False):
        return None
    text = re.sub(r"[.!?]+$", "", text.strip())
    text = _PREFIX.sub("", text)
    bare = _NO.sub("", text)
    correction = bare != text
    text = _PREFIX.sub("", bare)
    text = re.sub(r"[,\s]+(?:please|now)$", "", text, flags=re.I).strip()
    if not text:
        return None
    if call := _scroll(text):
        return call
    if re.fullmatch(r"(?:send|post|submit|publish)(?: it| this| that| now|"
                    r" the (?:message|email|mail|reply|post|form))*", text, re.I):
        return _call("steer_send")
    if found := re.fullmatch(r"(?:reply|respond|answer)(?: to (?:him|her|them|it|this|that|the (?:message|email|mail)|"
                             r"[a-z]+))?(?: (?:saying|with|that|by saying))? (.+)", text, re.I):
        return _call("steer_reply", text=found[1].strip(" '\""))
    if re.fullmatch(r"right[- ]?click(?: on)? (?:it|this|that|here)", text, re.I):
        return _call("mouse", action="right", target="")
    if re.fullmatch(r"(?:not that one,? )?the one (?:below|above|after|next to it)", text, re.I):
        return _call("steer_pick", which="other", correction=False)
    if re.fullmatch(r"skip (?:the )?(intro|ad|ads|recap|credits)", text, re.I):
        return _call("steer_click", text="skip " + text.rsplit(" ", 1)[1].lower())
    if found := re.fullmatch(r"(?:go|switch|jump) to (?:the )?(first|second|third|fourth|fifth|sixth|seventh|eighth|"
                             r"last) tab", text, re.I):
        return _call("steer_key", key=_TABS[found[1].lower()])
    for pattern, key in _KEYS:
        if pattern.fullmatch(text):
            return _call("steer_key", key=key)
    if _VAGUE.fullmatch(text) and not re.search(rf"{_ORDINAL} {_NOUN}$", text, re.I):
        return None  # "select the report" names a kind of thing, not words on the screen: the model decides
    plain = re.sub(r"\s*,\s*", " ", text)
    for pattern in _PICKS:
        if found := pattern.fullmatch(plain):
            which = found[1].lower()
            return _call("steer_pick", which="other" if which == "next" else which, correction=correction)
    if found := _THIS.fullmatch(plain):
        return _call("steer_this", play=bool(found[2]), correction=correction)
    if found := _MY_PROFILE_IS.fullmatch(text):
        return _call("steer_remember_profile", name=found[1].strip())
    if found := _PROFILE.fullmatch(plain):
        name = "" if found[1] else (found[2] or found[3]).strip()
        if not re.fullmatch(r"(?:a|an|the|this|that|new|my|your|his|her)", name, re.I):
            return _call("steer_profile", name=name)
    if found := _URL.fullmatch(text):
        site = (found[1] or found[2] or found[3]).strip()
        if not re.fullmatch(r"(?:a|an|the|this|that|my|its?|web|website)", site, re.I):
            return _call("steer_type_url", site=site)
    if found := _ENTER.fullmatch(text):
        return _call("steer_enter", browser=bool(found[1]))
    if (found := _PAGE_TAB.fullmatch(text)) and not _NOT_TABS.fullmatch(found[1]):
        return _call("steer_click", text=found[1], tab=True)
    if (found := _TAB.fullmatch(text)) and not _NOT_TABS.fullmatch(found[2]):
        return _call("steer_tab", name=found[2], mine=(found[1] or "").strip().lower() in {"my", "our"})
    if (found := _OUR.fullmatch(text)) and not _NOT_PROGRAMS.fullmatch(found[1]):
        return _call("steer_window", name=found[1])
    if found := _SELECT.fullmatch(text):
        target = _GENRE.sub("", found[1].strip())
        target = re.sub(r"^(?:(?:on|the|a|an) )+", "", target, flags=re.I)
        target = re.sub(r" (?:movie|film|show|video|thumbnail|button|link|option|genre|category)$", "", target,
                        flags=re.I).strip(" '\",")
        if target and not _NOT_WORDS.search(target) and not _claimed_elsewhere(text):
            return _call("steer_click", text=target)
    return None
