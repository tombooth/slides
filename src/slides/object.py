from typing import Optional
from uuid import uuid4

from .base import Operation


class Object(Operation):
    object_id: str
    children: list[Operation]

    def __init__(
        self,
        object_id: Optional[str] = None,
        key: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)

        if object_id is not None:
            self.object_id = object_id
            self._new = False
        else:
            self.object_id = str(uuid4())
            self._new = True

        # ``key`` is a general-purpose, slide-scoped stable-identity hint. When set
        # (and no explicit object_id was given) the object_id is later derived from
        # the slide's object_id + key so it stays the same across runs.
        self.key = key
        self._explicit_id = object_id is not None

        self.children = []

    def __call__(self, *children: list[Operation]):
        self.children = children
        return self
