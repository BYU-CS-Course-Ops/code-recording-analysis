"""Detect edits that only reformat existing text."""

# A reformat may also carry a few other changes (e.g. a typo fixed in the same edit).
REFORMAT_MAX_CHAR_CHANGES = 5


def _within_edit_distance(a: str, b: str, limit: int) -> bool:
    """Whether the Levenshtein distance between `a` and `b` is at most `limit`."""
    while a and b and a[0] == b[0]:
        a, b = a[1:], b[1:]
    while a and b and a[-1] == b[-1]:
        a, b = a[:-1], b[:-1]
    if abs(len(a) - len(b)) > limit:
        return False
    # Banded DP: only cells within `limit` of the diagonal can stay within the limit.
    previous = {j: j for j in range(min(len(b), limit) + 1)}
    for i in range(1, len(a) + 1):
        current = {}
        for j in range(max(0, i - limit), min(len(b), i + limit) + 1):
            if j == 0:
                current[j] = i
                continue
            current[j] = min(
                previous.get(j - 1, limit + 1) + (a[i - 1] != b[j - 1]),
                previous.get(j, limit + 1) + 1,
                current.get(j - 1, limit + 1) + 1,
            )
        previous = current
    return previous.get(len(b), limit + 1) <= limit


def is_reformat_edit(event: dict) -> bool:
    """
    Whether an edit only reformatted text that was already there.

    A formatter (e.g. Ctrl+Shift+L) rewrites a region with different indentation
    and spacing: the old and new fragments are the same once all whitespace is
    removed, and the whitespace itself changed. A few other characters may differ
    (REFORMAT_MAX_CHAR_CHANGES), since a reformat is often combined with a small fix.
    """
    old = event.get("oldFragment", "")
    new = event.get("newFragment", "")
    if not old.strip() or old == new:
        return False
    if [c for c in old if c.isspace()] == [c for c in new if c.isspace()]:
        return False  # no whitespace changed, so this isn't a reformat
    old_compact, new_compact = "".join(old.split()), "".join(new.split())
    return _within_edit_distance(old_compact, new_compact, REFORMAT_MAX_CHAR_CHANGES)
