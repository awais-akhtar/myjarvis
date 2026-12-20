"""Spoken writing steps: "write hello", "give two line space", "write a paragraph about teamwork", "save it".

Tried before the general commands, so it stays narrow: documents, presentations, emails to someone, form fields,
spreadsheet cells, notes, the journal and "save it as NAME" are all left to the features that already do them.
"""
import re

from ..models.types import Call

ACTIONS = {"write_text", "write_line", "new_line", "blank_lines", "press_tab", "add_space", "compose_text",
           "delete_typed", "save_file"}
_PREFIX = re.compile(r"^(?:(?:please|can you|could you|would you|will you|okay|ok|and|then|now|also)\b[\s,]*)+", re.I)
_NUMBERS = {"a": 1, "an": 1, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_N = rf"(\d{{1,2}}|{'|'.join(_NUMBERS)})"
_GIVE = r"(?:give|leave|add|insert|put)(?: me)?"
_VERB = r"(?:write|type)(?: (?:down|out))?"
_BEGIN = rf"(?:(?:start|begin) (?:writing|typing)|{_VERB})"
_SAYING = r"(?:saying|that says|which says|as)[:,]?"
_KIND = r"(paragraph|letter|e-?mail body|list|poem|story|essay)"
# Things another feature makes or sends; "write a ... " for these is not dictation.
_ELSEWHERE = re.compile(
    r"(?:(?:me|us|him|her|them) )?(?:(?:a|an|the|my|this|some) )?(?:(?:new|short|long|quick|full|detailed|word|"
    r"excel|power ?point|formal) )*(?:e-?mail|mail|message|reply|report|presentation|slides?|slide ?show|deck|"
    r"document|proposal|"
    r"spreadsheet|sheet|note|file|folder|code|script|program|paragraph|letter|essay|story|poem|list|summary|"
    r"article|resume|cv)\b.*|(?:it|this|that)(?: down)?|(?:in|into|to) (?:my |the )?(?:journal|diary|notes?)\b.*|"
    r"(?:today's|todays|the current|the|my) (?:date|time|address|name|phone(?: number)?|e-?mail)\b.*", re.I)
# A destination means the sentence belongs to the field, cell or app commands.
_DESTINATION = re.compile(
    r".+ (?:in|into|to|on) (?:the |my )?(?:[\w' ]{0,30}?(?:field|box|input|search bar|address bar)|cell \w+|"
    r"notepad|wordpad|microsoft word|excel|chrome|edge|firefox|paint)(?: app| window)?", re.I)


def _number(word: str | None) -> int:
    return int(word) if word and word.isdigit() else _NUMBERS.get((word or "one").lower(), 1)


def _call(name: str, **arguments) -> Call:
    return Call("direct", name, arguments)


def _unquote(text: str) -> str:
    text = text.strip()
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "'\"" else text


def _compose(text: str) -> Call | None:
    found = re.fullmatch(rf"{_BEGIN}(?: me)? (?:(?:a |an |the )?(?:(short|long|small|brief) )?{_KIND}|"
                         rf"{_N}(?: short)? lines)(?: to (?P<to>[^@]+?))?"
                         r" (?:about|on|regarding|(?<=list )of) (?P<topic>.+)",
                         text, re.I)
    if found:
        size, kind, count, to, topic = found.groups()
        kind = "lines" if count else kind.lower().replace("e-mail", "email")
        kind = f"{size.lower()} {kind}" if size and kind != "email body" else kind
        topic = f"{topic} (addressed to {to})" if to else topic
        return _call("compose_text", kind=kind, topic=topic, **({"lines": _number(count)} if count else {}))
    if found := re.fullmatch(r"(?:start|begin) (?:writing|typing) (?:about|on) (.+)", text, re.I):
        return _call("compose_text", kind="paragraph", topic=found[1])
    return None


def _keys(text: str) -> Call | None:
    if found := re.fullmatch(rf"(?:{_GIVE} )?(?:{_N} )?(?:new|next)[- ]?lines?|(?:go to |move to )(?:the )?"
                             r"(?:new|next) line", text, re.I):
        return _call("new_line", count=_number(found[1]))
    if found := re.fullmatch(rf"{_GIVE} (?:{_N}[- ])?(?:(?:blank|empty)[- ]lines?|lines?[- ](?:spaces?|gaps?)|lines?)|"
                             rf"{_GIVE} (?:a )?(?:space|gap) of {_N} lines?|leave (?:{_N} )?lines?", text, re.I):
        return _call("blank_lines", count=_number(found[1] or found[2] or found[3]))
    if found := re.fullmatch(rf"{_GIVE} (?:{_N}[- ])?ta[bp]s?(?: spaces?)?", text, re.I):
        return _call("press_tab", count=_number(found[1]))
    if found := re.fullmatch(rf"{_GIVE} (?:{_N} )?(?:blank )?spaces?", text, re.I):
        return _call("add_space", count=_number(found[1]))
    return None


def match_writing(text: str) -> Call | None:
    text = _PREFIX.sub("", text.strip())
    text = re.sub(r"(?:,? please)?[.\s]*$|,? please[?!]+$", "", text, flags=re.I)
    if re.fullmatch(r"save (?:it|this|that|the file|this file|the document|this document)(?: now)?", text, re.I):
        return _call("save_file")
    if re.fullmatch(r"(?:delete|erase|remove) that|(?:delete|erase|remove) what you (?:just )?(?:typed|wrote)|"
                    r"undo (?:that |the last )?(?:typing|writing)|undo what you (?:just )?(?:typed|wrote)",
                    text, re.I):
        return _call("delete_typed")
    if found := re.fullmatch(rf"{_VERB} (?:a |the )?(?:heading|title|sentence) (?:saying|that says) (.+)", text, re.I):
        return _call("write_line", text=_unquote(found[1]), position="any")
    if re.fullmatch(r"(?:start )?(?:a )?new paragraph", text, re.I):
        return _call("blank_lines", count=1)
    if found := re.fullmatch(r"(?:name|call) it (.{1,80})", text, re.I):
        return _call("write_text", text=_unquote(found[1]))
    if call := _keys(text) or _compose(text):
        return call
    if _DESTINATION.fullmatch(text):
        return None
    line = re.fullmatch(rf"(?:{_BEGIN} )?(?:(?:a|an|the|on (?:a|the)) )?(?:(first|new|next|second|third) )?line"
                        rf"(?: {_SAYING}| ?:)? (.+)", text, re.I)
    # Without a verb only "new line saying X" / "next line saying X" is a writing request.
    if line and (re.match(_BEGIN, text, re.I)
                 or re.match(rf"(?:(?:a|the) )?(?:new|next) line {_SAYING} ", text, re.I)):
        which = (line[1] or "").lower()
        # "write a line about X" asks for something to be composed, which this does not guess at.
        if re.match(r"(?:about|on|of|for) ", line[2], re.I):
            return _call("compose_text", kind="lines", topic=line[2].split(" ", 1)[1], lines=1)
        position = "first" if which == "first" else "new" if which else "any"
        return _call("write_line", text=_unquote(line[2]), position=position)
    if found := re.fullmatch(rf"{_VERB} (.+)", text, re.I | re.S):
        words = re.sub(r" (?:in (?:it|here|there)|over there)$", "", found[1].strip(), flags=re.I)
        if words[:1] not in "'\"" and _ELSEWHERE.fullmatch(words):
            return None
        if re.match(r"""(['"]).*\1 (?:in|into|to) """, words):
            return None
        return _call("write_text", text=_unquote(words))
    return None
