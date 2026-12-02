import random

from recan.session import analyze_events
from recan.top_bottom import top_to_bottom_counts, top_to_bottom_percent


def edit(offset, new="", old=""):
    return {"type": "edit", "offset": offset, "oldFragment": old, "newFragment": new}


def typed(text, start=0):
    return [edit(start + i, c) for i, c in enumerate(text)]


def test_pure_top_to_bottom():
    assert top_to_bottom_counts(typed("hello")) == (5, 5)


def test_empty():
    assert top_to_bottom_counts([]) == (0, 0)
    assert top_to_bottom_percent([]) is None


def test_typos_deleted_and_retyped_do_not_matter():
    entries = typed("abc") + [edit(2, old="c"), edit(1, old="b")] + typed("xyz", start=1)
    assert top_to_bottom_counts(entries) == (4, 4)


def test_backspacing_everything_and_retyping_in_order_is_still_in_order():
    entries = typed("hello") + [edit(0, old="hello")] + typed("world")
    assert top_to_bottom_counts(entries) == (5, 5)


def test_deleted_text_is_not_counted():
    entries = typed("abcdef") + [edit(3, old="def")]
    assert top_to_bottom_counts(entries) == (3, 3)


def test_going_back_to_edit_inside_the_text_costs_those_characters():
    entries = typed("abcdef") + [edit(1, "XYZ")]
    assert top_to_bottom_counts(entries) == (6, 9)


def test_main_block_first_then_the_rest_above_it_loses_only_the_main_block():
    main, above = "m" * 40, "a" * 960
    entries = typed(main) + [edit(i, c) for i, c in enumerate(above)]  # `above` goes in front of main
    assert top_to_bottom_counts(entries) == (960, 1000)


def test_writing_blocks_bottom_up_scores_low():
    blocks = ["a" * 25, "b" * 25, "c" * 25, "d" * 25]
    entries = []
    for block in reversed(blocks):  # each new block goes above the previous ones
        entries += [edit(i, c) for i, c in enumerate(block)]
    assert top_to_bottom_percent(entries) == 25.0


def test_starter_code_is_not_counted():
    entries = [{"type": "initialSnapshot", "document_text": "starter\n"}] + typed("mine", start=8)
    assert top_to_bottom_counts(entries) == (4, 4)


def test_snapshot_recoveries_are_not_counted():
    entries = typed("abc") + [{"type": "documentSnapshot", "document_text": "abcXYZ"}] + typed("!", start=6)
    assert top_to_bottom_counts(entries) == (1, 1)


def _typed_file(n_lines):
    text = "".join(f"line_{i} = {i}\n" for i in range(n_lines))
    return [{"type": "edit", "document": "a.py", "timestamp": f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}Z",
             "offset": i, "oldFragment": "", "newFragment": c} for i, c in enumerate(text)]


def test_file_written_in_order_is_high_severity():
    session = analyze_events(_typed_file(40))
    assert session["top_to_bottom_flagged"] is True
    assert session["review_severity"] == "HIGH"


def test_short_files_are_not_flagged():
    session = analyze_events(_typed_file(3))
    assert session["top_to_bottom_flagged"] is False
    assert session["review_severity"] is None


def test_file_written_out_of_order_is_not_flagged():
    lines = [f"line_{i} = {i}\n" for i in range(40)]
    random.Random(1).shuffle(lines)
    events, document = [], ""
    for i, line in enumerate(lines):
        # Insert each line at its sorted position among those already written.
        position = sum(len(l) for l in document.splitlines(keepends=True)
                       if int(l.split()[0].split("_")[1]) < int(line.split()[0].split("_")[1]))
        for j, c in enumerate(line):
            events.append({"type": "edit", "document": "a.py", "timestamp": f"2026-01-01T00:{(i * 20 + j) // 60:02d}:{(i * 20 + j) % 60:02d}Z",
                           "offset": position + j, "oldFragment": "", "newFragment": c})
        document = document[:position] + line + document[position:]
    session = analyze_events(events)
    assert session["top_to_bottom_flagged"] is False
