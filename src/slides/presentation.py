import json
import logging

from googleapiclient.discovery import build
from google.auth import default
from google.oauth2.credentials import Credentials
from typing import Optional

from .api_types import Dimension, InsertStrategy, OnConflict, SlideConflictError
from .page import Slide

_logger = logging.getLogger("slides")


def _insertion_index(
    slides: tuple[Slide, ...],
    k: int,
    deck: list[str],
    insert: InsertStrategy = InsertStrategy.APPEND,
) -> int:
    """Where to insert the new slide ``slides[k]`` given the current ``deck`` order.

    Thin wrapper that delegates to the ``insert`` strategy; the positioning logic
    lives on the strategy classes in ``api_types`` (``APPEND`` reproduces the
    batch-neighbour anchoring used before strategies existed).
    """
    return insert.insertion_index(slides, k, deck)


def _resolve_requests(
    slides: tuple[Slide, ...],
    existing_order: list[str],
    element_ids: dict[str, list[str]],
    on_conflict: OnConflict,
    insert: InsertStrategy = InsertStrategy.APPEND,
    logger: logging.Logger = _logger,
) -> list[dict]:
    """Turn the requested slides into batchUpdate requests, applying ``on_conflict``.

    ``existing_order`` is the ordered list of live slide object_ids and ``element_ids``
    maps each live slide object_id to its page element object_ids. ``insert`` decides
    where new slides land (append/prepend/after). Pure and network-free: it simulates
    the deck as it emits requests so insertion indices match how Google applies batch
    requests sequentially.
    """
    insert.validate(existing_order)

    deck = list(existing_order)
    existing = set(existing_order)
    requests: list[dict] = []

    for k, slide in enumerate(slides):
        object_id = slide.object_id

        if object_id not in existing:
            index = insert.insertion_index(slides, k, deck)
            requests.extend(slide.compile(insertion_index=index))
            deck.insert(index, object_id)
        elif on_conflict is OnConflict.REPLACE:
            # Keep the slide where it is; only its contents are replaced. Elements
            # flagged editable that already exist live are preserved: they're kept
            # out of the clear list and skipped during compile (via live_element_ids).
            live_ids = element_ids.get(object_id, [])
            editable = slide.editable_element_ids()
            clear_ids = [eid for eid in live_ids if eid not in editable]
            requests.extend(
                slide.compile(
                    clear_element_ids=clear_ids,
                    live_element_ids=set(live_ids),
                )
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
        insert: InsertStrategy = InsertStrategy.APPEND,
        on_conflict: OnConflict = OnConflict.WARN,
    ):
        """
        Batches the changes to the presentation.

        A new slide always anchors to its batch neighbours first when any are
        already in the deck. ``insert`` only decides the fallback position for new
        slides with no such neighbour: ``InsertStrategy.APPEND`` (default) appends
        at the end, ``InsertStrategy.PREPEND`` puts them at the front, and
        ``InsertStrategy.AFTER("<id>")`` puts them immediately after an existing
        slide (raising ``ValueError`` if that id isn't in the live deck). The
        relative order of new slides is always preserved.

        ``on_conflict`` decides what happens when a slide's object_id already exists in
        the live presentation: WARN (default) logs and skips it, REPLACE wipes the
        existing slide's contents in place, and ERROR raises ``SlideConflictError``.
        """

        insert = InsertStrategy.parse(insert)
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

        requests = _resolve_requests(
            slides, existing_order, element_ids, on_conflict, insert
        )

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
