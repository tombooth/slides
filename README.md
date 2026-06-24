
# slides

A python library that uses [Yoga](https://github.com/facebook/yoga) to make
laying out Google Slides easy.

You can find an example in `./example.py`

## Inserting slides

A batch always anchors a new slide to its batch neighbours when any of them are
already in the deck (so id-based ordering keeps working). The `insert` strategy
only chooses where new slides land when they have no such neighbour — the common
case when a batch is made up entirely of new slides. Existing slides (matched by
`object_id`) still update in place per `on_conflict`:

```python
from slides import InsertStrategy

presentation.batch(slide_x, slide_y)                                 # append (default)
presentation.batch(slide_x, slide_y, insert=InsertStrategy.PREPEND)  # front of the deck
presentation.batch(slide_x, slide_y, insert=InsertStrategy.AFTER("slide_id"))
```

`InsertStrategy.AFTER("slide_id")` puts new slides immediately after the existing
slide with that id, raising `ValueError` if the id isn't in the deck.

## Preserving human-edited text boxes

Flag a text box with `editable=True` to mark it as something a human will fill in.
Once the box exists on the slide, re-running the deck leaves it **completely
untouched** — text, position, size and styling all stay exactly as the human left
them — instead of being wiped and recreated:

```python
text_box(editable=True, key="speaker-notes")(
    insert_text("Add your notes here"),  # initial placeholder, only used on creation
)
```

`key` is a stable, slide-scoped id: it only has to be unique within the slide, and
the library namespaces it under the slide's `object_id` to keep the box's identity
stable across runs (and across layout changes — the key is position-independent).
`key` is **required** when `editable=True`; alternatively pass an explicit,
globally-unique `object_id` instead.

Preservation only kicks in when:

- the **slide has a stable `object_id`** (so it's matched across runs), and
- the deck is applied with `presentation.batch(..., on_conflict="replace")`.

The first run creates the box with whatever `insert_text(...)` content you provide;
every later `replace` run keeps whatever the human has since typed.