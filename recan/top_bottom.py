"""Measure how much of a recording was written strictly top to bottom.

A student copying an answer from another screen types it in order, so every
new character lands directly after the point where their last character went.

Each run of in-order typing has a *cursor*: the end of the text written so far
in that run, ignoring trailing whitespace. Typing at a cursor continues the run
and moves the cursor forward; deleting at it (backspace) pulls it back. Edits
anywhere else start a new cursor and never move existing ones except to keep
them aligned with the text.

Every cursor has a weight that grows with the length of its run (and drains as
text is typed elsewhere, so returning to an old spot after a long stretch
elsewhere has to build trust again), so a long
stretch of in-order typing counts in full, while the few characters typed after
jumping to a new spot (a rename, a typo fix, a line added mid-file) count for
almost nothing. Writing `main` at the bottom and then the rest of the file top
to bottom therefore still scores well: the second run ramps up to full weight.
Whitespace reformats are ignored.
"""

from dataclasses import dataclass

from recan.reformat import is_reformat_edit
from recan.structure import Entry
from recan.utils import splice

# Editors insert these as one edit and leave the cursor between the two characters.
AUTO_CLOSE_PAIRS = {"()", "[]", "{}", '""', "''", "``"}
# The recorder may instead log the closer as its own edit right after the opener.
CLOSERS = {pair[0]: pair[1] for pair in AUTO_CLOSE_PAIRS}

MAX_CURSORS = 16
# A file that scores above this percent is flagged for review (HIGH severity),
# but only once enough was typed for the score to mean something.
HIGH_SEVERITY_PERCENT = 80
MIN_CHARS_FOR_SEVERITY = 200
# A run's n-th character counts n / RAMP_CHARS, capped at 1.
RAMP_CHARS = 50


@dataclass
class _Cursor:
    pos: int
    # Auto-inserted closing characters (and trailing whitespace) just after pos.
    tail: str = ""
    # Opener typed by this cursor's previous edit, if any.
    just_opened: str = ""
    # Characters typed in order in this run so far; sets the weight. It drains by
    # the characters typed elsewhere since the cursor was last used.
    run: int = 0
    last_total: int = 0  # total characters inserted when this cursor was last used


def _weight_sum(run: int, count: int) -> float:
    """Total weight of `count` characters typed after `run` earlier ones."""
    if run >= RAMP_CHARS:
        return float(count)
    return sum(min(1.0, (run + k) / RAMP_CHARS) for k in range(count))


def _on_blank_line(document: str, offset: int) -> bool:
    start = document.rfind("\n", 0, offset) + 1
    end = document.find("\n", offset)
    return not document[start:len(document) if end < 0 else end].strip()


def _shift(cursor: _Cursor, offset: int, old: str, new: str) -> None:
    """Keep a cursor aligned with the text after an edit elsewhere."""
    old_end = offset + len(old)
    if old_end <= cursor.pos:
        cursor.pos += len(new) - len(old)
    elif offset < cursor.pos:
        cursor.pos = offset + len(new)
        cursor.tail = ""
    cursor.just_opened = ""


def _owner(cursors: list[_Cursor], before: str, offset: int, old: str) -> _Cursor | None:
    """The cursor this edit continues, if any."""
    old_end = offset + len(old)
    for cursor in cursors:
        if not old and offset == cursor.pos:
            return cursor
    for cursor in cursors:
        if not old:
            if cursor.pos < offset <= cursor.pos + len(cursor.tail):
                return cursor  # typed over auto-inserted closers
            if offset < cursor.pos and not before[offset:cursor.pos].strip():
                return cursor  # typing before only trailing whitespace
        elif offset <= cursor.pos <= old_end:
            return cursor  # backspace, or replacing text across the cursor
    return None


def _advance(cursor: _Cursor, offset: int, old: str, new: str, before: str) -> float:
    """Apply an edit this cursor owns; return the weighted count of its characters."""
    old_end = offset + len(old)
    opened, cursor.just_opened = cursor.just_opened, ""
    if old:
        cursor.tail = cursor.tail[max(0, old_end - cursor.pos):]
        cursor.pos = offset + len(new)
        cursor.run = max(0, cursor.run - len(old))
        return 0.0
    if offset < cursor.pos:
        # The whitespace between here and the old position now sits after the cursor.
        cursor.tail = before[offset:cursor.pos] + cursor.tail
        cursor.pos = offset
    elif offset > cursor.pos:
        cursor.tail = cursor.tail[offset - cursor.pos:]
        cursor.pos = offset
    if opened and new == CLOSERS[opened]:
        cursor.tail = new + cursor.tail  # auto-inserted closer: cursor stays before it
    elif new in AUTO_CLOSE_PAIRS:
        cursor.tail = new[1:] + cursor.tail
        cursor.pos += 1
    else:
        cursor.pos += len(new)
        if new in CLOSERS:
            cursor.just_opened = new
    weight = _weight_sum(cursor.run, len(new))
    cursor.run += len(new)
    return weight


def _merge(cursors: list[_Cursor]) -> list[_Cursor]:
    """Merge cursors that landed on the same spot; keep the best-established few."""
    by_pos: dict[int, _Cursor] = {}
    for cursor in cursors:  # least recently used first, so later ones win ties
        kept = by_pos.get(cursor.pos)
        if kept is None or cursor.run >= kept.run:
            by_pos[cursor.pos] = cursor
    merged = [c for c in cursors if by_pos[c.pos] is c]
    if len(merged) > MAX_CURSORS:
        newest = merged[-1]
        weakest = min((c for c in merged if c is not newest), key=lambda c: c.run)
        merged.remove(weakest)
    return merged


def top_to_bottom_counts(entries: list[Entry]) -> tuple[float, int]:
    """Return (weighted characters written in order, total characters inserted)."""
    cursors: list[_Cursor] = []  # least recently used first
    sequential = 0.0
    total = 0
    document = ""
    started = False
    for entry in entries:
        kind = entry.get("type")
        if kind == "initialSnapshot":
            document = entry["document_text"]
            continue
        if kind == "documentSnapshot":
            document = entry["document_text"]
            for cursor in cursors:
                cursor.pos = min(cursor.pos, len(document))
            continue
        if kind != "edit":
            continue
        offset, old, new = entry["offset"], entry["oldFragment"], entry["newFragment"]
        before, document = document, splice(document, offset, old, new)

        if is_reformat_edit(entry):
            # A formatter rewrote existing text: neither written nor skipped.
            for cursor in cursors:
                _shift(cursor, offset, old, new)
            continue

        total += len(new)
        owner = _owner(cursors, before, offset, old)
        for cursor in cursors:
            if cursor is not owner:
                _shift(cursor, offset, old, new)
        if owner is not None:
            owner.run = max(0, owner.run - (total - len(new) - owner.last_total))
            sequential += _advance(owner, offset, old, new, before)
            owner.last_total = total
            cursors.remove(owner)
            cursors.append(owner)
        elif new:
            # Typing somewhere new starts a run. The recording's first run is the
            # student's starting point, so it begins at full weight.
            cursor = _Cursor(offset, run=0 if started else RAMP_CHARS, last_total=total)
            sequential += _advance(cursor, offset, old, new, before)
            cursors.append(cursor)
        started = started or bool(new)
        cursors = _merge(cursors)
    return sequential, total


def top_to_bottom_percent(entries: list[Entry]) -> float | None:
    """Percent of inserted characters written in order; None if nothing was typed."""
    sequential, total = top_to_bottom_counts(entries)
    return 100 * sequential / total if total else None


def top_to_bottom_flagged(entries: list[Entry]) -> bool:
    """Whether the file is written in order enough to flag for review."""
    sequential, total = top_to_bottom_counts(entries)
    return total >= MIN_CHARS_FOR_SEVERITY and 100 * sequential / total > HIGH_SEVERITY_PERCENT
