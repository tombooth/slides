from slides.page import Slide


def test_create():
    slide = Slide()

    requests = slide.compile()

    assert any("createSlide" in request for request in requests)
    assert not any("deleteObject" in request for request in requests)


def test_update():
    # Supplying an object_id no longer forces a delete+create. The slide is never
    # self-deleted; replacement happens at batch time via clear_element_ids.
    object_id = "wibble"
    slide = Slide(object_id=object_id)

    requests = slide.compile()

    assert any(
        "createSlide" in request and request["createSlide"]["objectId"] == object_id
        for request in requests
    )
    assert not any("deleteObject" in request for request in requests)


def test_compile_insertion_index():
    slide = Slide()

    requests = slide.compile(insertion_index=3)

    create = next(
        request["createSlide"] for request in requests if "createSlide" in request
    )
    assert create["insertionIndex"] == 3

    # Absent when not supplied.
    assert "insertionIndex" not in slide.compile()[0]["createSlide"]


def test_compile_clear_element_ids():
    object_id = "wibble"
    slide = Slide(object_id=object_id)

    requests = slide.compile(clear_element_ids=["e1", "e2"])

    deleted = [
        request["deleteObject"]["objectId"]
        for request in requests
        if "deleteObject" in request
    ]
    assert deleted == ["e1", "e2"]
    # The slide itself is kept, and no new page is created.
    assert object_id not in deleted
    assert not any("createSlide" in request for request in requests)
