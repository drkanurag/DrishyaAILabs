# Event and metric dictionary

## Ingestion contract

A record represents a source transition. An example for a disposable test site follows. Replace the site code and timestamp before using it.

```json
{
  "site_id": "TRAINING",
  "source_event_id": "example-0001",
  "asset_id": "asset-07",
  "console_id": "console-1",
  "tag_name": "TEMP-07",
  "alarm_type": "Temperature",
  "priority": "HIGH",
  "state": "ACTIVE",
  "occurred_at": "2026-11-01T12:00:00+05:30",
  "message": "Training example"
}
```

| Field | Definition |
| --- | --- |
| site_id / source_event_id | Required. Source IDs must be stable and unique within the site. |
| tag_name / alarm_type | Required tag and category. Provide a stable tag for both activation and clear. |
| occurred_at | Source time with UTC offset. Storage uses UTC. received_at is the application receipt time. |
| state | ACTIVE starts or repeats a condition. CLEARED closes it. ACKNOWLEDGED records acknowledgement without clearing. |
| priority | LOW, MEDIUM, HIGH or CRITICAL. MEDIUM is the input default. |
| asset_id / console_id | Optional equipment and operator console. Missing console becomes UNASSIGNED for workload windows. |
| message / raw_payload | Optional text up to 500 characters and optional JSON object. Do not include credentials or private records. |
| event_id / provenance / seq | Server identifier, ingestion channel and replay order. The cursor follows insertion, independent of source time. |
| acknowledged_by / acknowledged_at | Identity and server time for a local acknowledgement. These fields do not change source state. |

## Reading the dashboard

- **Active alarms** count tags whose latest activation or clear as of now is ACTIVE, including conditions from earlier shifts. Receipt time and event ID break timestamp ties. **Activations** count ACTIVE rows in the chosen period. The hourly series groups observed hours by full UTC date and hour.
- **Chattering** requires the initial activation and at least two further activations of that tag within 30 minutes, including the boundary. Peak repeats exclude the first activation. Model feature names such as `repeat_30m` count prior activations before a cutoff, including the first. The historical check requires three.
- **Flood** uses each console's closed trailing ten-minute interval. Default entry is 10 activations, exit below 5. Console policy overrides the site wildcard. The episode can end during silence. Duration is measured from crossing entry. A period that starts during a burst can miss some preceding context.
- **Bad actors** shows activation share, repeats after the first, intervals, priority counts and comparison with the prior equal period. Closed minutes use complete activation-to-clear pairs observed within the window.
- **Equipment to review** lists up to 25 assets with three or more current activations and either rising activations or at least two incidents created across both periods. Check whether reporting coverage changed.
- **Workload index** caps the sum at 100. Default points are 10 per active high or critical tag, 4 per unit of flood peak above entry including the crossing, 6 per chattering tag, 8 per affected high-criticality asset, 5 per open incident and 4 per repeat flood. Bands start at 30 and 60. Weight variables are `RISK_HIGH_ACTIVE`, `RISK_PEAK_EXCESS`, `RISK_CHATTERING`, `RISK_CRITICAL_ASSETS`, `RISK_OPEN_INCIDENTS` and `RISK_REPEAT_FLOODS`. These are configurable heuristics without field calibration.
- **What-if** excludes selected tags, activations with an observed clear sooner than the proposed delay, and repeated activations inside the proposed interval since the last retained activation. The preview compares volume, repeats, priorities and console flood minutes. Simultaneous console minutes can overlap.
- **Feedback warning** requires five or more prediction responses with over 35% marked incorrect or false alert. Feedback is unverified. It does not measure statistical drift.

The what-if calculation first excludes selected tags and activations followed by a sufficiently prompt observed clear. It then applies per-tag debounce and optional grouping. The first remaining message starts a group for one console, asset and priority. The next message at or beyond the chosen interval starts another group. Rows without an asset or console remain separate. Handling minutes multiply message counts by the user-supplied seconds per message and divide by 60. No staffing, queueing, control action or causal benefit is inferred.

Bad Actors reports activations in the selected period after the most recent recorded manual implementation for the tag. An absent record yields an unavailable count. The application records a reviewer's statement and cannot verify any external implementation.
