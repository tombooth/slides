from collections import defaultdict
from typing import Optional

from .api_types import Type, ContentAlignment, Alignment, OpaqueColor
from .base import Layout
from .page import Box, PageElement


class Shape(PageElement):
    type: Type

    def __init__(
        self,
        type: Type,
        content_alignment: Optional[str | ContentAlignment] = None,
        background_color: Optional[str | OpaqueColor] = None,
        border_color: Optional[str | OpaqueColor] = None,
        editable: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.type = type
        self.content_alignment = ContentAlignment.parse(content_alignment)
        self.background_color = OpaqueColor.parse(background_color)
        self.border_color = OpaqueColor.parse(border_color)
        self.editable = editable

        # An editable shape must keep the same object_id across runs so its content
        # can be matched and preserved; require a stable key (or an explicit id).
        if self.editable and self.key is None and not self._explicit_id:
            raise ValueError(
                "editable=True requires a stable key= (or an explicit object_id=)"
            )

    def _style_shape(self, _: Optional[Layout] = None) -> list[dict]:
        shapeProperties = defaultdict(dict)

        if self.content_alignment:
            shapeProperties["contentAlignment"] = self.content_alignment

        if self.border:
            shapeProperties["outline"]["weight"] = self.border.to_dict()

        if self.border_color:
            shapeProperties["outline"]["outlineFill"] = {
                "solidFill": {"color": self.border_color.to_dict()},
            }

        if self.background_color:
            shapeProperties["shapeBackgroundFill"] = {
                "propertyState": "RENDERED",
                "solidFill": {"color": self.background_color.to_dict()},
            }

        fields = ",".join(shapeProperties.keys())

        if len(shapeProperties) == 0:
            return []
        else:
            return [
                {
                    "updateShapeProperties": {
                        "objectId": self.object_id,
                        "fields": fields,
                        "shapeProperties": shapeProperties,
                    }
                }
            ]

    def compile(self, layout: Optional[Layout] = None) -> list[dict]:
        if layout is None:
            layout = Layout(self).calculate()
        else:
            layout = layout.push(self)

        if self.editable and self.object_id in layout.live_element_ids:
            # The shape already exists and is flagged for human editing: leave it
            # completely untouched so any content/styling the human entered survives.
            return []

        # A shape is created when it has no live counterpart yet — either a brand new
        # shape, or an editable one appearing for the first time.
        if self._new or self.editable:
            requests = [
                {
                    "createShape": {
                        "objectId": self.object_id,
                        "shapeType": self.type,
                        "elementProperties": self._element_properties(layout),
                    },
                },
            ]
        else:
            requests = []

        requests += self._style_shape(layout)

        return requests + [
            request
            for child in self.children
            for request in child.compile(layout=layout)
        ]


class TextBox(Shape):
    def __init__(
        self,
        alignment: Optional[str | Alignment] = None,
        **kwargs,
    ):
        kwargs["type"] = Type.TEXT_BOX
        super().__init__(**kwargs)
        self.alignment = Alignment.parse(alignment)

    def _resolve_inherited(self, layout: Optional[Layout], attr: str):
        if layout is not None:
            for parent in layout.parents:
                if isinstance(parent, Box):
                    value = getattr(parent, attr, None)
                    if value is not None:
                        return value
        return getattr(self, attr, None)

    def _style_shape(self, layout: Optional[Layout] = None) -> list[dict]:
        requests = super()._style_shape(layout)

        style_requests = []
        paragraph_style = {}

        if self.alignment:
            paragraph_style["alignment"] = self.alignment

        paragraph_fields = ",".join(paragraph_style.keys())

        if len(paragraph_style) > 0:
            style_requests += [
                {
                    "updateParagraphStyle": {
                        "objectId": self.object_id,
                        "textRange": {"type": "ALL"},
                        "fields": paragraph_fields,
                        "style": paragraph_style,
                    }
                }
            ]

        text_style = {}

        color = self._resolve_inherited(layout, "color")
        font_family = self._resolve_inherited(layout, "font_family")
        font_size = self._resolve_inherited(layout, "font_size")
        font_weight = self._resolve_inherited(layout, "font_weight")

        if color is not None:
            text_style["foregroundColor"] = {
                "opaqueColor": color.to_dict(),
            }

        if font_family is not None:
            text_style["fontFamily"] = font_family

        if font_size is not None:
            text_style["fontSize"] = font_size.to_dict()

        if font_weight is not None:
            text_style["weightedFontFamily"] = {
                "fontFamily": font_family if font_family is not None else "Arial",
                "weight": int(font_weight),
            }

        text_fields = ",".join(text_style.keys())

        if len(text_style) > 0:
            style_requests += [
                {
                    "updateTextStyle": {
                        "objectId": self.object_id,
                        "textRange": {"type": "ALL"},
                        "fields": text_fields,
                        "style": text_style,
                    }
                }
            ]

        if len(style_requests) > 0:
            # there has to be text before we can set the alignment
            requests += (
                [
                    {
                        "insertText": {
                            "objectId": self.object_id,
                            "text": "[holding]",
                        }
                    },
                ]
                + style_requests
                + [
                    {
                        "deleteText": {
                            "objectId": self.object_id,
                            "textRange": {"type": "ALL"},
                        }
                    },
                ]
            )

        return requests


def text_box(**kwargs) -> TextBox:
    return TextBox(**kwargs)
