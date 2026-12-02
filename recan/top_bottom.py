"""Measure how much of a file was written top to bottom.

A student copying an answer from another screen types it in order, so the
finished file reads in the same order it was created. Every character that
survives in the final file gets the order it was typed in; the score is the
largest group of characters whose creation order matches their position, as a
share of the file (a longest increasing subsequence).

Only surviving characters count, so typos that were deleted and retyped, and
text that was later removed, don't matter. Writing the whole file out of order
(bottom-up, or `main` first and the rest above it) shows up as a lower score.
Starter code and recovered snapshots weren't typed by the student, so they are
left out.
"""

from bisect import bisect_left

from recan.structure import Entry

# A file that scores above this percent is flagged for review (HIGH severity),
# but only once enough was written for the score to mean something.
HIGH_SEVERITY_PERCENT = 80
MIN_CHARS_FOR_SEVERITY = 200


def _creation_order(entries: list[Entry]) -> list[int]:
    """Creation order of each surviving typed character, in file order."""
    order: list[int] = []  # one per character of the document; -1 = not typed by the student
    next_id = 0
    for entry in entries:
        kind = entry.get("type")
        if kind in ("initialSnapshot", "documentSnapshot"):
            order = [-1] * len(entry["document_text"])
        elif kind == "edit":
            offset, old, new = entry["offset"], entry["oldFragment"], entry["newFragment"]
            order[offset:offset + len(old)] = range(next_id, next_id + len(new))
            next_id += len(new)
    return [i for i in order if i >= 0]


def top_to_bottom_counts(entries: list[Entry]) -> tuple[int, int]:
    """Return (characters in the longest in-order group, typed characters in the final file)."""
    order = _creation_order(entries)
    tails: list[int] = []  # tails[k]: smallest last id of an in-order group of length k + 1
    for item in order:
        index = bisect_left(tails, item)
        if index == len(tails):
            tails.append(item)
        else:
            tails[index] = item
    return len(tails), len(order)


def top_to_bottom_percent(entries: list[Entry]) -> float | None:
    """Percent of the file written in order; None if nothing was typed."""
    in_order, total = top_to_bottom_counts(entries)
    return 100 * in_order / total if total else None


def top_to_bottom_flagged(entries: list[Entry]) -> bool:
    """Whether the file is written in order enough to flag for review."""
    in_order, total = top_to_bottom_counts(entries)
    return total >= MIN_CHARS_FOR_SEVERITY and 100 * in_order / total > HIGH_SEVERITY_PERCENT
