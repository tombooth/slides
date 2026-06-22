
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