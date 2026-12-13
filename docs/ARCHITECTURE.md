# Architecture and boundaries

The deployed path is the Next.js App Router, FastAPI and SQLAlchemy Core. The standalone legacy scripts and notebooks are offline research tools. They do not inherit FastAPI access controls.

```mermaid
flowchart TD
  U["Browser"] --> N["Next.js same-origin proxy"]
  N --> F["FastAPI middleware"]
  F --> R["Redis request limits"]
  F --> S["Session, membership and permission checks"]
  S --> W["Workflow services"]
  S --> I["Ingestion"]
  I --> P["Event, replay and notification transaction"]
  W --> D["Site-scoped SQL"]
  P --> D
  D --> Q["PostgreSQL or local SQLite"]
  Q --> T["SSE cursor reader"]
  T --> N
```

## Investigations

```mermaid
flowchart TD
  A["Question and selected site"] --> B["Match tags, asset IDs and terms"]
  B --> C["Retrieve registry links, events, incidents and approved excerpts"]
  C --> D{"Relevant evidence found?"}
  D -->|No| E["Insufficient evidence"]
  D -->|Yes| F["Rank and retain up to ten records"]
  F --> G{"Configured HTTPS selector?"}
  G -->|No| H["Return local excerpts"]
  G -->|Yes| I["Validate returned IDs against retrieved records"]
  I -->|Invalid or unavailable| H
  I -->|Valid| J["Selected excerpts"]
  J --> K["Persist investigation and evidence"]
  H --> K
```

Retrieval is lexical over the site's registry, 250 recent incidents, 500 document chunks and 500 recent events, with a check of the latest 100 relevant-category feedback records and an additional historical repeated-tag query. Document chunks contain up to 600 characters with a 50-character overlap. An ID match or a shared asset can be useful evidence without establishing causality. Check timestamps and context manually. A configured provider receives the question and excerpts. It returns `citation_ids` only. Before selection an optional HTTPS embedding service reranks lexical candidates with cosine similarity. Questions about shifts also search major events in the last 30 approved reports. No provider command is executed.

## Processing and scaling

The web client scopes calls to one plant. Switching plant remounts the workspace. Redis supplies counters when configured. The database holds stream order and historical rows. A subscriber starts at the site tail or replays after the supplied cursor in batches of 100. It rechecks authorization and sends heartbeats during quiet periods. Treat delivery as at least once and deduplicate by event ID.

Analytics and reports run on demand. The Handover screen submits a FastAPI background task. The database records its queued, running and terminal states. Each API process checks for abandoned work every ten seconds. A conditional claim grants a five-minute lease. Claims expire after interruption. Three attempts are allowed. A transaction checks ownership before publishing the report, notification and completion state. The report window ends at execution time. Event lists are paged, while window analytics still materialize data frames. The replay log needs retention planning. Request counters and subscriber counts are per worker. No independent scheduler, distributed analytical cache or historian service is running. The ML comparison command runs separately and writes research reports. It cannot activate a classifier.
