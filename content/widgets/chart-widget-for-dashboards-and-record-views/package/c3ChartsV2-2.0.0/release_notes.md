## What's New

- Fixed two C3 Charts widgets on the same page rendering into one container. The chart div was keyed off the saved config's `correlationValue`, so two placements carrying the same value both resolved to the first widget's div -- the last chart to render won and the other pane stayed blank. The container is now keyed off the host-assigned per-placement id.

### Previous

- Fixed a race on hard page refresh where the chart could stay blank until the refresh icon was clicked. The view now waits for the dynamically injected c3.js library to finish loading before rendering, so charts appear on first paint.
- Applying a catalog example now also adopts the example's display title, so the widget title matches the chosen example.

## Previous

- Resolved an issue where charts were rendering without displaying any data. This occurred particularly when a picklist or lookup field was selected as a data source. The widget now correctly handles these field types, ensuring data is displayed as expected in the C3 charts.