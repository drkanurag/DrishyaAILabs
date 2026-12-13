> Historical document from before the transformation. See the [current implementation report](IMPLEMENTATION_REPORT.md) and [architecture](ARCHITECTURE.md) for current behavior.

# Alarm Intelligence system design

## Boundaries

The system is split by business capability, not by a technical layer. Every
service is stateless, has a versioned HTTP contract and reads only its own
published model artifact at startup. The gateway is the only public container;
services communicate on the internal Compose network.

```mermaid
flowchart LR
  C[Dashboard or client] --> G[API Gateway :8080]
  G --> S[Severity service]
  G --> T[Alarm-type service]
  G --> M[Sequence service]
  S --> SM[external_severity_model.joblib]
  T --> TM[alarm_type_model.joblib]
  M --> MM[next_alarm_markov.json]
  W[IM009B workbook] --> P[Offline training jobs]
  P --> SM
  P --> TM
  P --> MM
```

## Service contracts

| Service | Responsibility | Endpoint | Artifact |
| --- | --- | --- | --- |
| Severity | Classify a source severity level from event-time fields | `POST /v1/severity/predictions` | `external_severity_model.joblib` |
| Alarm type | Classify the tag taxonomy using the workbook's designated split | `POST /v1/alarm-types/predictions` | `alarm_type_model.joblib` |
| Sequence | Return likely next alarm types from the validated Markov matrix | `POST /v1/next-alarm/predictions` | `next_alarm_markov.json` |
| Gateway | Authenticate/rate-limit at deployment and route versioned calls | `POST /v1/...` | none |

All services expose `GET /healthz`. API schemas validate inputs at the edge;
models are never retrained inside a request. Training is an offline, explicit
operation that publishes immutable artifacts after evaluation.

## Data and ML controls

- Workbook copies are deduplicated by SHA-256 before training.
- Severity uses a chronological hold-out and no target-derived feature.
- Alarm type excludes the one-hot columns that directly encode its target and
  evaluates on the workbook's separate test sheet.
- The `P(Y=1)`, `Z` and `Exp(Z)` columns are retained only as legacy reference
  fields; they are not treated as observed labels.
- Markov transition rows are validated to sum to one before publication.
- Numeric severity-code ordering is unknown, so no safety escalation policy is
  inferred from it.

## Deployment rules

Build all artifacts before deployment, then run `docker compose up --build`.
Persist model versions in an artifact registry/object store in production rather
than the container filesystem. Add an identity-aware gateway, request tracing,
structured logs, rate limits and service-level metrics at the deployment edge.
