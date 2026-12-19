> Historical document from before the transformation. See the [current implementation report](IMPLEMENTATION_REPORT.md) and [architecture](ARCHITECTURE.md) for current behavior.

# Initial Repository Audit

## Existing functionality
- The repository includes SAGD descriptive analysis, CHB chattering model
  experiments, Markov next-alarm analysis, three FastAPI prediction services,
  a gateway, Docker Compose deployment, generated reports, and Streamlit
  dashboards.
- The supplied-workbook pipeline is reproducible and exports 13 analytical
  charts plus model and report artifacts.

## Missing functionality
- No point-in-time historical feature pipeline for chattering prediction.
- The live console is a form-based prototype; it lacks an industrial operations
  overview, incident workflow, shift handover, and explainability views.
- No persistent alarm event store, authentication, audit trail, API authorization,
  or rate limiting.
- No automated drift monitoring, artifact registry, or model provenance.

## Bugs and reliability risks
- The primary chattering implementation uses ATD, alarm type, month, hour and
  week fields and is not suitable for robust early-warning prediction.
- Some dashboards require generated artifacts and silently depend on the
  pipeline having run first.
- Tests assert exact legacy workbook rows and chart counts, making regeneration
  brittle if the authorized workbook is updated.
- Docker services expose no health-check dependencies or resource limits.

## Data leakage and model reliability
- Existing tests explicitly exclude target/legacy fields, but ATD can represent
  future or elapsed state and is not a complete point-in-time feature set.
- Trailing event history must be used for recurrence features; future events
  must remain inaccessible to prediction-time features.
- GroupKFold and chronological evaluation mitigate some risks, but single
  hold-out results should not be presented as production operational certainty.

## Architecture and UX
- Streamlit is appropriate for analysis and internal demos but is not a
  substitute for an authenticated operations application.
- Microservices are independent but share a monolithic artifact layout.
- The dashboard has overlapping legacy and case-specific views rather than one
  coherent operator workflow.

## Security and deployment
- Gateway forwarding accepts payloads but has no authentication or rate limiting.
- Container builds run as root and do not pin OS-level dependencies.
- Sensitive workbook copies and model artifacts require access controls and
  reproducible provenance in production.

## Proposed implementation plan
1. Add reusable trailing-window temporal, chattering and flood feature helpers.
2. Preserve and validate existing pipelines while making the dashboard a
   clear plant-intelligence command center.
3. Add API health/readiness, request tracing, and artifact validation.
4. Integrate persistent event storage and incident workflow incrementally.
5. Replace demo-only metrics with deployment and model-monitoring evidence.
