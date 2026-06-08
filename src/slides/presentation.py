import json
import logging

from googleapiclient.discovery import build
from google.auth import default
from google.oauth2.credentials import Credentials
from typing import Optional

from .api_types import Dimension, OnConflict, SlideConflictError
from .page import Slide

_logger = logging.getLogger("slides")


def _insertion_index(slides: tuple[Slide, ...], k: int, deck: list[str]) -> int:
    """Where to insert the new slide ``slides[k]`` given the current ``deck`` order.

    A new slide is anchored to its neighbours in the batch list:
    1. immediately after the nearest preceding batch slide present in the deck;
    2. otherwise immediately before the nearest following batch slide already in the
       deck (an existing slide);
    3. otherwise appended at the end (preserves the previous append-at-end behaviour
       for a lone new slide with no referenced neighbours).
    """
    for j in range(k - 1, -1, -1):
        if slides[j].object_id in deck:
            return deck.index(slides[j].object_id) + 1
    for j in range(k + 1, len(slides)):
        if slides[j].object_id in deck:
            return deck.index(slides[j].object_id)
    return len(deck)


def _resolve_requests(
    slides: tuple[Slide, ...],
    existing_order: list[str],
    element_ids: dict[str, list[str]],
    on_conflict: OnConflict,
    logger: logging.Logger = _logger,
) -> list[dict]:
    """Turn the requested slides into batchUpdate requests, applying ``on_conflict``.

    ``existing_order`` is the ordered list of live slide object_ids and ``element_ids``
    maps each live slide object_id to its page element object_ids. Pure and
    network-free: it simulates the deck as it emits requests so insertion indices match
    how Google applies batch requests sequentially.
    """
    deck = list(existing_order)
    existing = set(existing_order)
    requests: list[dict] = []

    for k, slide in enumerate(slides):
        object_id = slide.object_id

        if object_id not in existing:
            index = _insertion_index(slides, k, deck)
            requests.extend(slide.compile(insertion_index=index))
            deck.insert(index, object_id)
        elif on_conflict is OnConflict.REPLACE:
            # Keep the slide where it is; only its contents are replaced.
            requests.extend(
                slide.compile(clear_element_ids=element_ids.get(object_id, []))
            )
        elif on_conflict is OnConflict.ERROR:
            raise SlideConflictError(
                f"Slide with object_id '{object_id}' already exists; on_conflict=ERROR"
            )
        else:  # OnConflict.WARN
            logger.warning(
                "Slide with object_id '%s' already exists; skipping (on_conflict=WARN)",
                object_id,
            )

    return requests


class Presentation:

    def __init__(
        self,
        id: str,
        width: Dimension,
        height: Dimension,
        credentials: Optional[Credentials] = None,
    ):
        self.id = id
        self.width = width
        self.height = height
        self._credentials = credentials

    def slide(self, **kwargs) -> Slide:
        """
        Creates or updates a slide.

        If you want to update, pass in an object_id
        """

        default_kwargs = {
            "width": self.width,
            "height": self.height,
        }
        merged_kwargs = {**default_kwargs, **kwargs}
        slide = Slide(**merged_kwargs)

        return slide

    def batch(
        self,
        *slides: Slide,
        credentials: Optional[Credentials] = None,
        on_conflict: OnConflict = OnConflict.WARN,
    ):
        """
        Batches the changes to the presentation.

        ``on_conflict`` decides what happens when a slide's object_id already exists in
        the live presentation: WARN (default) logs and skips it, REPLACE wipes the
        existing slide's contents in place, and ERROR raises ``SlideConflictError``.
        """

        on_conflict = OnConflict.parse(on_conflict)

        if credentials is None:
            if self._credentials is not None:
                credentials = self._credentials
            else:
                credentials, _ = default(
                    scopes=["https://www.googleapis.com/auth/presentations"]
                )

        # Build the Google Slides API service
        service = build("slides", "v1", credentials=credentials)

        # Read the current deck so we can detect conflicts and position new slides.
        live = service.presentations().get(presentationId=self.id).execute()
        slides_live = live.get("slides", [])
        existing_order = [slide["objectId"] for slide in slides_live]
        element_ids = {
            slide["objectId"]: [
                element["objectId"] for element in slide.get("pageElements", [])
            ]
            for slide in slides_live
        }

        requests = _resolve_requests(slides, existing_order, element_ids, on_conflict)

        _logger.debug(json.dumps(requests))

        if not requests:
            return

        _logger.debug(
            service.presentations()
            .batchUpdate(
                presentationId=self.id,
                body={"requests": requests},
            )
            .execute()
        )
