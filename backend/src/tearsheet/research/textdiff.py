"""What changed in a section of a report since an earlier one.

Cohen, Malloy and Nguyen ("Lazy Prices", 2020) found that companies mostly copy last year's text,
and that those which change it a lot tend to do worse afterwards. So the changes are what to read.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

# Paragraphs that share more than this part of their words are versions of the same one.
_SAME_PARAGRAPH = 0.5

_WORD = re.compile(r"[a-z]+")


@dataclass(frozen=True)
class Piece:
    """Part of a changed paragraph."""

    kind: Literal["same", "added", "removed"]
    text: str


@dataclass(frozen=True)
class Change:
    """A paragraph that is new, gone or reworded. `words` counts the words that differ."""

    kind: Literal["added", "removed", "reworded"]
    pieces: list[Piece]
    words: int


@dataclass(frozen=True)
class Comparison:
    """How two versions of a section differ.

    `similarity` is the cosine similarity of their word counts, the measure used in "Lazy Prices".
    1 means the same words equally often. Changes are ordered by size.
    """

    similarity: float
    words: int
    words_before: int
    words_added: int
    words_removed: int
    changes: list[Change]


def compare_text(before: Sequence[str], after: Sequence[str]) -> Comparison:
    """Compare two versions of a section, given as paragraphs.

    Paragraphs in which only numbers changed count as unchanged. In a management discussion those
    are nearly all of them, and the tables show the numbers better.
    """
    known = Counter(_normal(p) for p in before)
    fresh = []
    for paragraph in after:
        if known[_normal(paragraph)] > 0:
            known[_normal(paragraph)] -= 1
        else:
            fresh.append(paragraph)
    gone = []
    for paragraph in before:
        if known[_normal(paragraph)] > 0:
            known[_normal(paragraph)] -= 1
            gone.append(paragraph)

    changes = []
    remaining = set(range(len(gone)))
    for new, old in _pair(fresh, gone):
        if old is None:
            changes.append(Change("added", [Piece("added", fresh[new])], _length(fresh[new])))
        else:
            remaining.discard(old)
            changes.append(_reword(gone[old], fresh[new]))
    changes += [
        Change("removed", [Piece("removed", gone[i])], _length(gone[i])) for i in sorted(remaining)
    ]
    pieces = [piece for change in changes for piece in change.pieces]
    return Comparison(
        similarity=_cosine(before, after),
        words=sum(map(_length, after)),
        words_before=sum(map(_length, before)),
        words_added=sum(_length(p.text) for p in pieces if p.kind == "added"),
        words_removed=sum(_length(p.text) for p in pieces if p.kind == "removed"),
        changes=sorted(changes, key=lambda change: -change.words),
    )


def _pair(fresh: Sequence[str], gone: Sequence[str]) -> list[tuple[int, int | None]]:
    """Match each new paragraph with the old one it most resembles, best matches first."""
    old_words = [Counter(_words(p)) for p in gone]
    scores = []
    for i, paragraph in enumerate(fresh):
        words = Counter(_words(paragraph))
        for j, other in enumerate(old_words):
            shared = 2 * (words & other).total() / max(1, words.total() + other.total())
            if shared > _SAME_PARAGRAPH:
                scores.append((shared, i, j))
    matches: dict[int, int] = {}
    taken: set[int] = set()
    for _, i, j in sorted(scores, key=lambda score: (-score[0], score[1], score[2])):
        if i not in matches and j not in taken:
            matches[i] = j
            taken.add(j)
    return [(i, matches.get(i)) for i in range(len(fresh))]


def _reword(before: str, after: str) -> Change:
    old, new = before.split(), after.split()
    pieces: list[Piece] = []
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    for operation, a, b, c, d in matcher.get_opcodes():
        if operation == "equal":
            pieces.append(Piece("same", " ".join(new[c:d])))
            continue
        if b > a:
            pieces.append(Piece("removed", " ".join(old[a:b])))
        if d > c:
            pieces.append(Piece("added", " ".join(new[c:d])))
    return Change("reworded", pieces, sum(_length(p.text) for p in pieces if p.kind != "same"))


def _cosine(before: Sequence[str], after: Sequence[str]) -> float:
    a = Counter(word for paragraph in before for word in _words(paragraph))
    b = Counter(word for paragraph in after for word in _words(paragraph))
    size = math.sqrt(sum(n * n for n in a.values()) * sum(n * n for n in b.values()))
    return sum(n * b[word] for word, n in a.items()) / size if size else 0.0


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _length(text: str) -> int:
    return len(text.split())


def _normal(text: str) -> str:
    """Return what makes a paragraph the same as another: its words, without any numbers."""
    return " ".join(_words(text))
