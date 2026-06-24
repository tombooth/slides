import pytest

from slides.api_types import OnConflict
from slides.operation import insert_text
from slides.page import Slide, _derive_object_id
from slides.presentation import _resolve_requests
from slides.shape import text_box


def _deleted_ids(requests):
    return [
        request["deleteObject"]["objectId"]
        for request in requests
        if "deleteObject" in request
    ]


def _created_shape_ids(requests):
    return [
        request["createShape"]["objectId"]
        for request in requests
        if "createShape" in request
    ]


def _inserted_text_ids(requests):
    return [
        request["insertText"]["objectId"]
        for request in requests
        if "insertText" in request
    ]


def test_editable_requires_key():
    with pytest.raises(ValueError, match="key"):
        text_box(editable=True)


def test_explicit_object_id_satisfies_editable():
    # An explicit object_id is enough; no key needed and it must not be overwritten.
    tb = text_box(editable=True, object_id="explicit-id")
    slide = Slide(object_id="slide1")(tb)

    slide._assign_keyed_ids()

    assert tb.object_id == "explicit-id"


def test_key_derives_stable_id():
    tb = text_box(editable=True, key="notes")
    slide = Slide(object_id="slide1")(tb)

    ids = slide.editable_element_ids()

    expected = _derive_object_id("slide1", "notes")
    assert tb.object_id == expected
    assert ids == {expected}


def test_key_id_is_position_independent():
    # Adding/reordering other boxes ahead of the keyed box must not change its id.
    keyed = text_box(editable=True, key="notes")
    Slide(object_id="slide1")(keyed)._assign_keyed_ids()
    id_alone = keyed.object_id

    keyed2 = text_box(editable=True, key="notes")
    Slide(object_id="slide1")(text_box()(insert_text("ahead")), keyed2)._assign_keyed_ids()

    assert keyed2.object_id == id_alone


def test_key_id_varies_by_key_and_slide():
    assert _derive_object_id("slide1", "a") != _derive_object_id("slide1", "b")
    assert _derive_object_id("slide1", "a") != _derive_object_id("slide2", "a")


def test_replace_preserves_existing_editable_box():
    editable_id = _derive_object_id("slide1", "notes")
    slide = Slide(object_id="slide1")(
        text_box(editable=True, key="notes")(insert_text("placeholder")),
        text_box()(insert_text("regenerated")),
    )

    # Live deck: the editable box (by its derived id) plus an old normal element.
    element_ids = {"slide1": [editable_id, "old-normal"]}
    requests = _resolve_requests(
        (slide,), ["slide1"], element_ids, OnConflict.REPLACE
    )

    # The editable box survives: not deleted, not recreated, no text touched.
    assert editable_id not in _deleted_ids(requests)
    assert editable_id not in _created_shape_ids(requests)
    assert editable_id not in _inserted_text_ids(requests)
    # The normal element is cleared and the new normal box is recreated.
    assert _deleted_ids(requests) == ["old-normal"]
    assert any(rid != editable_id for rid in _created_shape_ids(requests))


def test_editable_box_created_when_not_yet_live():
    editable_id = _derive_object_id("slide1", "notes")
    slide = Slide(object_id="slide1")(
        text_box(editable=True, key="notes")(insert_text("placeholder")),
    )

    # Live deck has the slide but not the editable box yet (first appearance).
    requests = _resolve_requests(
        (slide,), ["slide1"], {"slide1": ["old-normal"]}, OnConflict.REPLACE
    )

    assert editable_id in _created_shape_ids(requests)
    assert editable_id in _inserted_text_ids(requests)


def test_editable_box_created_on_new_slide():
    editable_id = _derive_object_id("slide1", "notes")
    slide = Slide(object_id="slide1")(
        text_box(editable=True, key="notes")(insert_text("placeholder")),
    )

    # Brand new slide (not in the live deck): the editable box is created normally.
    requests = _resolve_requests((slide,), [], {}, OnConflict.WARN)

    assert any("createSlide" in request for request in requests)
    assert editable_id in _created_shape_ids(requests)
