"""How the waiting room's English voice should say a name.

An English voice cannot read Tamil or Telugu letters, it stays silent. So those names are written by sound first.
This is only for the voice. The screen and the slip always show the name as it was typed.
"""
from __future__ import annotations

import re

_VOWELS = "a aa i ee u oo e e ai o o au".split()
TAMIL = {**dict(zip("அஆஇஈஉஊஎஏஐஒஓஔ", _VOWELS, strict=True)), "ஃ": ""}
TAMIL_SIGN = dict(zip("ாிீுூெேைொோௌ", _VOWELS[1:], strict=True))
TAMIL_LETTER = dict(zip("கஙசஞடணதநபமயரலவழளறனஜஷஸஹ", "k n s n t n th n p m y r l v l l r n j sh s h".split(), strict=True))
SOFT = {"க": "g", "ட": "d", "ப": "b", "ச": "s"}          # these sound softer inside a word, Murugan and not Murukan
NASAL = set("ஙஞணநமன")

TELUGU = {**dict(zip("అఆఇఈఉఊఎఏఐఒఓఔ", _VOWELS, strict=True)), "ఋ": "ru"}
TELUGU_SIGN = {**dict(zip("ాిీుూెేైొోౌ", _VOWELS[1:], strict=True)), "ృ": "ru"}
TELUGU_LETTER = dict(zip("కఖగఘఙచఛజఝఞటఠడఢణతథదధనపఫబభమయరఱలళవశషసహ",
                         "k kh g gh n ch ch j jh n t th d dh n th th d dh n p ph b bh m y r r l l v sh sh s h".split(), strict=True))


def _tamil(word: str) -> str:
    out = []
    for i, c in enumerate(word):
        after = word[i + 1:i + 2]
        if c in TAMIL_LETTER:
            stop = after == "்"
            before = word[i - 2:i - 1] if i > 1 and word[i - 1] == "்" else ""       # the letter joined in front of this one
            sound = TAMIL_LETTER[c]
            if c == "ச" and stop and word[i + 2:i + 3] == "ச":
                sound = ""                                                           # the second one says it, Pachai
            elif c == "ச" and before in ("ச", "ட"):
                sound = "ch"
            elif c == "ச" and before == "ஞ":
                sound = "j"                                                          # Anjali
            elif c == "ற" and before == "ற":
                sound = "r"
            elif c == "ற" and stop and word[i + 2:i + 3] == "ற":
                sound = "t"                                                          # Vetri
            elif c in SOFT and i and not stop and (not before or before in NASAL):
                sound = SOFT[c]
            out.append(sound if stop or after in TAMIL_SIGN and after else sound + "a")
        else:
            out.append(TAMIL_SIGN.get(c, TAMIL.get(c, "")))
    return "".join(out)


def _telugu(word: str) -> str:
    out = []
    for i, c in enumerate(word):
        after = word[i + 1:i + 2]
        if c in TELUGU_LETTER:
            out.append(TELUGU_LETTER[c] if after and (after == "్" or after in TELUGU_SIGN) else TELUGU_LETTER[c] + "a")
        elif c == "ం":
            out.append("m" if not after or after in "పఫబభమ" else "n")
        else:
            out.append(TELUGU_SIGN.get(c, TELUGU.get(c, "")))
    return "".join(out)


def in_english(name: str) -> str:
    """The name for an English voice. Empty when nothing in it can be said, then only the token is called."""
    words = []
    for w in re.findall(r"[^\W\d_\u0B80-\u0BFF\u0C00-\u0C7F]+(?:['’-][^\W\d_]+)*|[\u0B80-\u0BFF]+|[\u0C00-\u0C7F\u200c]+", name):
        if "\u0B80" <= w[0] <= "\u0BFF":
            w = _tamil(w).capitalize()
        elif "\u0C00" <= w[0] <= "\u0C7F":
            w = _telugu(w).capitalize()
        elif not w[0].isascii() and w[0] > "\u024F":
            continue                                        # another alphabet, an English voice cannot say it
        elif len(w) > 2 and w.isupper():
            w = w.capitalize()                              # RAVI would be spelled letter by letter
        if w:
            words.append(w)
    return " ".join(words)


def doctor(name: str) -> str:
    """Dr. A. Kavitha is said as Doctor A Kavitha. Some voices read Dr as drive."""
    return re.sub(r"^Dr\b", "Doctor", in_english(name))
