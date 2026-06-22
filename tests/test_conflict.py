import logging

import pytest

from slides.api_types import InsertStrategy, OnConflict, SlideConflictError
from slides.page import Slide
from slides.presentation import _resolve_requests, _insertion_index


def _create_indices(requests):
    """object_id -> insertionIndex (or None) for every createSlide in requests."""
    return {
        request["createSlide"]["objectId"]: request["createSlide"].get("insertionIndex")
        for request in requests
        if "createSlide" in request
    }


def _deleted_ids(requests):
    return [
        request["deleteObject"]["objectId"]
        for request in requests
        if "deleteObject" in request
    ]


def _final_order(existing_order, requests):
    """Replay createSlide requests over the live deck to get the resulting slide order.

    Mirrors how Google applies the batch sequentially: each createSlide inserts at its
    insertionIndex (or the end when absent). Replaced slides are kept, and the page
    element deletes don't affect slide order, so only createSlide requests move slides.
    """
    deck = list(existing_order)
    for request in requests:
        if "createSlide" in request:
            create = request["createSlide"]
            deck.insert(create.get("insertionIndex", len(deck)), create["objectId"])
    return deck


@pytest.mark.parametrize("strategy", list(OnConflict))
def test_no_conflict_plain_create(strategy):
    slides = (Slide(object_id="new"),)

    requests = _resolve_requests(slides, ["a", "b"], {}, strategy)

    assert _create_indices(requests) == {"new": 2}  # appended at the end
    assert _deleted_ids(requests) == []


def test_auto_uuid_never_conflicts():
    slide = Slide()  # random object_id

    requests = _resolve_requests((slide,), ["a", "b"], {}, OnConflict.ERROR)

    assert slide.object_id in _create_indices(requests)
    assert _deleted_ids(requests) == []


def test_replace_wipes_contents_keeps_slide():
    slides = (Slide(object_id="a"),)

    requests = _resolve_requests(slides, ["a"], {"a": ["e1", "e2"]}, OnConflict.REPLACE)

    assert _deleted_ids(requests) == ["e1", "e2"]
    assert "a" not in _deleted_ids(requests)  # the slide itself is preserved
    assert _create_indices(requests) == {}  # no new page created


def test_error_strategy_raises():
    slides = (Slide(object_id="a"),)

    with pytest.raises(SlideConflictError, match="'a'"):
        _resolve_requests(slides, ["a"], {"a": []}, OnConflict.ERROR)


def test_warn_strategy_skips_and_logs(caplog):
    slides = (Slide(object_id="a"),)

    with caplog.at_level(logging.WARNING, logger="slides"):
        requests = _resolve_requests(slides, ["a"], {"a": ["e1"]}, OnConflict.WARN)

    assert requests == []  # existing slide untouched
    assert any("already exists" in record.message for record in caplog.records)


def test_new_slide_inserted_between_existing():
    # batch order [A, newX, B] over deck [A, B] -> newX lands between A and B.
    slides = (Slide(object_id="A"), Slide(object_id="X"), Slide(object_id="B"))

    requests = _resolve_requests(slides, ["A", "B"], {}, OnConflict.WARN)

    assert _create_indices(requests) == {"X": 1}


def test_new_slide_before_existing():
    slides = (Slide(object_id="X"), Slide(object_id="A"))

    requests = _resolve_requests(slides, ["A", "B"], {}, OnConflict.WARN)

    assert _create_indices(requests) == {"X": 0}


def test_lone_new_slide_appends():
    slides = (Slide(object_id="X"),)

    requests = _resolve_requests(slides, ["A", "B"], {}, OnConflict.WARN)

    assert _create_indices(requests) == {"X": 2}


def test_consecutive_new_slides_stack_in_order():
    slides = (Slide(object_id="A"), Slide(object_id="X"), Slide(object_id="Y"))

    requests = _resolve_requests(slides, ["A"], {}, OnConflict.WARN)

    assert _create_indices(requests) == {"X": 1, "Y": 2}


def test_replaced_slide_is_a_valid_anchor():
    # A is replaced (stays at index 0); the new slide X anchors after it.
    slides = (Slide(object_id="A"), Slide(object_id="X"))

    requests = _resolve_requests(slides, ["A"], {"A": ["e1"]}, OnConflict.REPLACE)

    assert _deleted_ids(requests) == ["e1"]
    assert _create_indices(requests) == {"X": 1}


def test_insertion_index_helper_directly():
    slides = (Slide(object_id="A"), Slide(object_id="X"), Slide(object_id="B"))
    assert _insertion_index(slides, 1, ["A", "B"]) == 1


def test_combined_replace_and_insert_keeps_order():
    # Deck [A, B, C]; replace every existing slide in place and interleave three new
    # slides between them. The new slides must land between their neighbours, not at the
    # end, and the replaced slides must stay put (contents cleared, slide kept).
    slides = (
        Slide(object_id="A"),
        Slide(object_id="N1"),
        Slide(object_id="B"),
        Slide(object_id="N2"),
        Slide(object_id="C"),
        Slide(object_id="N3"),
    )
    element_ids = {"A": ["a1"], "B": ["b1", "b2"], "C": ["c1"]}

    requests = _resolve_requests(
        slides, ["A", "B", "C"], element_ids, OnConflict.REPLACE
    )

    assert _final_order(["A", "B", "C"], requests) == ["A", "N1", "B", "N2", "C", "N3"]
    # Every existing slide's contents are wiped, and no slide object is deleted.
    assert _deleted_ids(requests) == ["a1", "b1", "b2", "c1"]


def test_combined_warn_skips_still_anchor_new_slides():
    # WARN leaves B untouched, but a skipped existing slide is still a valid anchor for
    # new slides inserted around it.
    slides = (Slide(object_id="N1"), Slide(object_id="B"), Slide(object_id="N2"))

    requests = _resolve_requests(
        slides, ["A", "B", "C"], {"B": ["b1"]}, OnConflict.WARN
    )

    assert _final_order(["A", "B", "C"], requests) == ["A", "N1", "B", "N2", "C"]
    assert _deleted_ids(requests) == []  # WARN never touches the existing slide


# --- insert strategies (append / prepend / after) ---------------------------


def test_append_default_unchanged():
    # The default strategy reproduces the previous append-at-end behaviour.
    slides = (Slide(object_id="X"),)

    requests = _resolve_requests(slides, ["A", "B"], {}, OnConflict.WARN)

    assert _create_indices(requests) == {"X": 2}


def test_prepend_new_slides_stack_at_front():
    slides = (Slide(object_id="X"), Slide(object_id="Y"), Slide(object_id="Z"))

    requests = _resolve_requests(
        slides, ["A", "B"], {}, OnConflict.WARN, InsertStrategy.PREPEND
    )

    # Stacked in batch order at the front of the deck.
    assert _create_indices(requests) == {"X": 0, "Y": 1, "Z": 2}
    assert _final_order(["A", "B"], requests) == ["X", "Y", "Z", "A", "B"]


def test_after_inserts_following_target_id():
    slides = (Slide(object_id="X"), Slide(object_id="Y"))

    requests = _resolve_requests(
        slides, ["A", "B", "C"], {}, OnConflict.WARN, InsertStrategy.AFTER("C")
    )

    assert _final_order(["A", "B", "C"], requests) == ["A", "B", "C", "X", "Y"]


def test_after_keeps_batch_order_for_multiple():
    # Inserting after a middle slide keeps the new slides in batch order.
    slides = (Slide(object_id="X"), Slide(object_id="Y"))

    requests = _resolve_requests(
        slides, ["A", "B", "C"], {}, OnConflict.WARN, InsertStrategy.AFTER("A")
    )

    assert _create_indices(requests) == {"X": 1, "Y": 2}
    assert _final_order(["A", "B", "C"], requests) == ["A", "X", "Y", "B", "C"]


def test_strategy_respects_batch_neighbour_anchoring():
    # All strategies honour batch-neighbour anchoring first: A is updated in place
    # (REPLACE) and the new slide X anchors right after its preceding neighbour A,
    # not at the AFTER("C") fallback. The fallback only applies without a neighbour.
    slides = (Slide(object_id="A"), Slide(object_id="X"))

    requests = _resolve_requests(
        slides, ["A", "B", "C"], {"A": ["a1"]}, OnConflict.REPLACE,
        InsertStrategy.AFTER("C"),
    )

    assert _deleted_ids(requests) == ["a1"]  # A's contents wiped in place
    assert _final_order(["A", "B", "C"], requests) == ["A", "X", "B", "C"]


def test_after_missing_target_raises():
    slides = (Slide(object_id="X"),)

    with pytest.raises(ValueError, match="Z"):
        _resolve_requests(
            slides, ["A", "B"], {}, OnConflict.WARN, InsertStrategy.AFTER("Z")
        )


def test_insert_strategy_parse():
    assert InsertStrategy.parse(None) is InsertStrategy.APPEND
    assert InsertStrategy.parse("append") is InsertStrategy.APPEND
    assert InsertStrategy.parse("PREPEND") is InsertStrategy.PREPEND

    after = InsertStrategy.AFTER("C")
    assert InsertStrategy.parse(after) is after

    with pytest.raises(ValueError):
        InsertStrategy.parse("after")  # needs a target id
    with pytest.raises(ValueError):
        InsertStrategy.parse("nonsense")
