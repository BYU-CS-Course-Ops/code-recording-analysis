from recan.top_bottom import top_to_bottom_counts


def edit(offset, new="", old=""):
    return {"type": "edit", "offset": offset, "oldFragment": old, "newFragment": new}


def typed(text):
    return [edit(i, c) for i, c in enumerate(text)]


def test_pure_top_to_bottom():
    assert top_to_bottom_counts(typed("hello")) == (5, 5)


def test_jump_back_not_counted_and_frontier_kept():
    entries = typed("abc") + [edit(1, "X")] + [edit(4, "d")]
    assert top_to_bottom_counts(entries) == (4, 5)


def test_backspace_decrements_frontier():
    entries = typed("abc") + [edit(2, old="c")] + [edit(2, "d")]
    assert top_to_bottom_counts(entries) == (4, 4)


def test_jump_into_existing_text_barely_counts():
    sequential, total = top_to_bottom_counts([edit(0, "a"), edit(5, "b"), edit(6, "c")])
    assert total == 3 and 1 <= sequential < 1.05


def test_empty():
    assert top_to_bottom_counts([]) == (0, 0)


def test_auto_closed_pair_typed_inside():
    # "(" inserts "()", then "x" is typed between them, then ")" is typed over.
    entries = [edit(0, "()"), edit(1, "x"), edit(3, "y")]
    assert top_to_bottom_counts(entries) == (4, 4)


def test_backspace_removes_auto_closed_pair():
    entries = [edit(0, "()"), edit(0, old="()"), edit(0, "a")]
    assert top_to_bottom_counts(entries) == (3, 3)


def test_jump_back_after_pair_still_not_counted():
    entries = typed("ab") + [edit(2, "()"), edit(1, "X")]
    assert top_to_bottom_counts(entries) == (4, 5)


def test_auto_closer_logged_as_separate_edit():
    # "(" then ")" auto-inserted at the same spot, then typing between, then typing over ")".
    entries = [edit(0, "("), edit(1, ")"), edit(1, "x"), edit(3, "y")]
    assert top_to_bottom_counts(entries) == (4, 4)


def test_reformat_is_ignored_and_keeps_frontier_aligned():
    text = "if x:\n  y\n"
    entries = typed(text) + [edit(0, "if x:\n    y\n", old=text), edit(len(text) + 2, "z")]
    assert top_to_bottom_counts(entries) == (len(text) + 1, len(text) + 1)


def test_typing_before_trailing_newline_is_still_at_the_end():
    # "ab\n" with the cursor placed before the final newline, then typing "cd".
    entries = typed("ab") + [edit(2, "\n"), edit(2, "c"), edit(3, "d")]
    assert top_to_bottom_counts(entries) == (5, 5)


def test_auto_closed_pair_before_trailing_newline():
    # Cursor sits before the file's final newline; "(" then an auto-inserted ")".
    entries = typed("ab") + [edit(2, "\n"), edit(2, "("), edit(3, ")"), edit(3, "x"), edit(5, "y")]
    assert top_to_bottom_counts(entries) == (7, 7)


def test_main_block_first_then_rest_top_to_bottom():
    main = "if x:\n    go()\n"
    # Write main, then go back to the top and write a long block above it in order.
    above = "".join(f"line_{i} = {i}\n" for i in range(60))
    entries = typed(main) + [edit(i, c) for i, c in enumerate(above)]
    sequential, total = top_to_bottom_counts(entries)
    assert total == len(main) + len(above)
    assert sequential > 0.95 * total


def test_short_jumps_into_existing_text_barely_count():
    # Typing a word in the middle of an existing line is an edit, not in-order writing.
    entries = typed("a = b\n") + [edit(4, "x"), edit(5, "y"), edit(6, "z")]
    sequential, total = top_to_bottom_counts(entries)
    assert total == 9 and 6 <= sequential < 6.1


def test_returning_to_an_old_spot_after_a_long_stretch_elsewhere_ramps_up_again():
    first = "".join(f"a{i} = {i}\n" for i in range(40))  # long run
    second = "".join(f"b{i} = {i}\n" for i in range(400))  # long run, written above it
    cont = "".join(f"c{i} = {i}\n" for i in range(10))  # back to the end of the first run
    entries = typed(first)
    entries += [edit(i, c) for i, c in enumerate(second)]
    entries += [edit(len(second) + len(first) + i, c) for i, c in enumerate(cont)]
    sequential, total = top_to_bottom_counts(entries)
    assert total == len(first) + len(second) + len(cont)
    # Each jump costs its ramp-up (about two thirds of RAMP_CHARS); without the
    # drain the return would be free and only the first ramp-up would be lost.
    assert total - sequential > 30


def _typed_file(n_lines):
    text = "".join(f"line_{i} = {i}\n" for i in range(n_lines))
    return [{"type": "edit", "document": "a.py", "timestamp": f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}Z",
             "offset": i, "oldFragment": "", "newFragment": c} for i, c in enumerate(text)]


def test_file_written_in_order_is_high_severity():
    from recan.session import analyze_events
    session = analyze_events(_typed_file(40))
    assert session["top_to_bottom_flagged"] is True
    assert session["review_severity"] == "HIGH"


def test_short_files_are_not_flagged():
    from recan.session import analyze_events
    session = analyze_events(_typed_file(3))
    assert session["top_to_bottom_flagged"] is False
    assert session["review_severity"] is None
