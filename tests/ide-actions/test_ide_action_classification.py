"""Exercise generated-edit detection, clustering, and classification together."""

import pytest

from recan.algorithm import build_matcher
from recan.session import analyze_events


def edit(fragment, *, timestamp="2026-01-01T00:00:01Z", old="", offset=0):
    return {"type": "edit", "document": "main.py", "timestamp": timestamp,
            "offset": offset, "oldFragment": old, "newFragment": fragment}


@pytest.mark.parametrize("fragment", ["()", "[]", "{}", "''", '""', "'''", '"""'])
def test_auto_close_is_an_ide_action_even_with_a_typed_character(fragment):
    session = analyze_events([
        edit(fragment),
        edit("x", offset=1, timestamp="2026-01-01T00:00:01.100Z"),
    ])
    annotation, = session["annotations"]
    assert annotation["kind"] == "ide_action"
    assert annotation["fragment"] == fragment[:1] + "x" + fragment[1:]
    assert session["total_pasted_chars"] == 0


def test_auto_close_does_not_hide_a_real_paste_in_the_same_cluster():
    session = analyze_events([
        edit("[]"),
        edit("print('pasted code')", offset=1, timestamp="2026-01-01T00:00:01.100Z"),
    ])
    assert session["annotations"][0]["kind"] == "unapproved_paste"


@pytest.mark.parametrize("fragment", [
    "def foo():\n    pass",
    "def foo():\n    pass\n",
    "def foo(a, b):\n\t...\n",
    "def foo(a: int) -> str:\n    pass\n",
    "    def foo():\n        pass\n\n",
    "def foo():\n    ",
    "def foo():\r\n    pass\r\n",
    'if __name__ == "__main__":\n    ',
    "if __name__ == '__main__':\n\tmain()",
    'if __name__ == "__main__":\n    main()\n',
    'if __name__ == "__main__":\r\n    main()\r\n',
])
def test_completed_templates_are_classified_as_ide_actions(fragment):
    events = [edit(fragment)]
    session = analyze_events(events, [build_matcher(events)])
    assert [a["kind"] for a in session["annotations"]] == ["ide_action"]
    assert session["annotations"][0]["review_severity"] == "LOW"
    assert session["review_severity"] == "LOW"


@pytest.mark.parametrize("fragment", [
    "def foo():\n",
    "def foo():\n    return 42\n",
    "def foo():\n    pass\nprint('extra code')\n",
    "def foo():\n    pass\n    print('extra code')\n",
    "def foo():\n    pass; print('extra code')",
    "print('extra code')\ndef foo():\n    pass\n",
    'if __name__ == "__main__":\n',
    'if __name__ == "__main__\':\n    main()',
    'if __name__ == "__main__":\n    main()\nprint("extra code")',
    'if __name__ == "__main__":\n    print("custom body")',
])
def test_incomplete_or_non_template_code_remains_a_paste(fragment):
    events = [edit(fragment)]
    session = analyze_events(events, [build_matcher(events)])
    assert [a["kind"] for a in session["annotations"]] == ["unapproved_paste"]
    assert session["annotations"][0]["review_severity"] == "HIGH"
    assert session["review_severity"] == "HIGH"


def test_template_detection_precedes_approved_and_internal_paste_matching():
    fragment = "def foo():\n    pass\n"
    history = [edit(fragment, timestamp="2026-01-01T00:00:00Z")]
    session = analyze_events([edit(fragment)], [build_matcher(history)], approved_pastes=fragment)
    kinds = [a["kind"] for a in session["annotations"]]
    assert kinds == ["ide_action"]
    assert session["review_severity"] == "LOW"


def test_template_in_cluster_is_detected_when_longest_fragment_is_not_a_stub():
    stub = "def foo():\n    pass\n"
    replacement = "def foo():\n    return 'completed template'\n"
    events = [edit(stub), edit(replacement, old=stub, timestamp="2026-01-01T00:00:01.010Z")]
    session = analyze_events(events, [build_matcher(events)])
    annotation, = session["annotations"]
    assert annotation["kind"] == "ide_action"
    assert (annotation["entry_start"], annotation["entry_end"]) == (0, 1)
    assert annotation["fragment"] == replacement
    assert session["snapshots"][-1]["document_text"] == replacement


def _paste_annotations(session):
    return [a for a in session["annotations"] if a["kind"] != "idle_gap"]


@pytest.mark.parametrize("opener, closer", [
    ("'", "'"), ('"', '"'), ("(", ")"), ("[", "]"), ("{", "}"), ("`", "`"),
    ("'''", "'''"), ('"""', '"""'),
])
def test_surrounding_selected_text_is_an_ide_action(opener, closer):
    """Selecting text and typing a quote/bracket makes the IDE wrap it, in a single edit."""
    typed = [edit(ch, offset=i, timestamp=f"2026-01-01T00:00:{i:02d}Z")
             for i, ch in enumerate("x.append(character)")]
    start = "x.append(".__len__()
    wrap = edit(opener + "character" + closer, old="character", offset=start,
                timestamp="2026-01-01T00:01:00Z")
    session = analyze_events([*typed, wrap])
    annotation, = _paste_annotations(session)
    assert annotation["kind"] == "ide_action"
    assert session["total_pasted_chars"] == 0


@pytest.mark.parametrize("old, new", [
    ("character", "'character"),              # unbalanced
    ("character", "'character\""),             # mismatched
    ("character", "(character]"),
    ("character", "'other'"),                  # replaces the text with something new
    ("character", "'character' + other"),      # wrapped, but with extra text added
    ("character", "'character'\nprint(x)"),
    ("", "'character'"),                       # nothing was selected: a plain insertion
])
def test_surround_lookalikes_are_still_pastes(old, new):
    typed = [edit(ch, offset=i, timestamp=f"2026-01-01T00:00:{i:02d}Z")
             for i, ch in enumerate("x.append(character)")]
    wrap = edit(new, old=old, offset=9, timestamp="2026-01-01T00:01:00Z")
    session = analyze_events([*typed, wrap])
    assert [a["kind"] for a in _paste_annotations(session)] == ["unapproved_paste"]


def test_whitespace_only_reformat_is_an_ide_action():
    old = "for i in range(3):\n  print(i)\n"
    new = "for i in range(3):\n    print(i)\n"
    session = analyze_events([
        edit(old),
        edit(new, old=old, timestamp="2026-01-01T00:00:05Z"),
    ])
    assert session["annotations"][-1]["kind"] == "ide_action"
    assert session["total_pasted_chars"] == len(old)


def test_reformat_with_a_small_typo_fix_is_an_ide_action():
    old = "for i in range(len(names)):\n  print(names[i], ages[i])\n"
    new = "for i in range(len(namess)):\n    print(names[i], ages[i])\n"
    session = analyze_events([
        edit(old),
        edit(new, old=old, timestamp="2026-01-01T00:00:05Z"),
    ])
    assert session["annotations"][-1]["kind"] == "ide_action"


def test_large_change_alongside_whitespace_is_still_a_paste():
    old = "x = foo(1)\ny = 2\n"
    new = "total = compute_everything(alpha, beta)\n"
    session = analyze_events([
        edit(old),
        edit(new, old=old, timestamp="2026-01-01T00:00:05Z"),
    ])
    assert session["annotations"][-1]["kind"] == "unapproved_paste"
