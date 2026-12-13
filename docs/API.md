# API guide

Use the same origin as the web app. Most endpoints are under `/api/v1`. In development, [interactive OpenAPI](http://127.0.0.1:8000/docs) is available on the directly started API. Browser traffic uses Next's rewrites. Production disables the generated docs.

## Generated contracts

The analytics and event list/detail response models in FastAPI are the source
for their generated frontend types. Regenerate the committed schema and
TypeScript definitions after changing those models:

```powershell
python scripts/export_openapi.py
cd frontend
npm run api:types
```

CI checks that both generated files are current. Other endpoints still need
explicit response models before their frontend types can be generated from a
fully authoritative contract.

## Authenticate and read

The example uses an existing local account. The session cookie stays in memory. For nonlocal deployments use HTTPS.

```python
from getpass import getpass
import httpx

with httpx.Client(base_url="http://127.0.0.1:3000/api/v1/", timeout=15) as client:
    def post(path, body=None):
        headers = {"X-CSRF-Token": client.cookies["drishya_csrf"]}
        return client.post(path, json=body, headers=headers).raise_for_status().json()

    client.get("auth/csrf").raise_for_status()
    user = post("auth/login", {"username": input("User "), "password": getpass()})["user"]
    scope = {"site_id": user["site_id"], "hours": 24}
    print(client.get("metrics/overview", params=scope).raise_for_status().json()["kpis"])
    post("auth/logout")
```

## Endpoint map

| Path relative to /api/v1 | Method and use |
| --- | --- |
| auth/csrf, auth/me, auth/users | GET challenge, profile or site accounts. POST auth/users creates or changes an account. |
| auth/login, auth/logout, auth/password | POST session start, revocation or password change. Re-read the CSRF cookie after login. |
| events, events/{id} | GET list or single record. List supports search, priority, state, asset_id, console_id, tag_name, start, end, hours, order, limit up to 500 and offset. POST events accepts one JSON record. |
| events/csv, events/simulate | POST raw UTF-8 text/csv with a header and 1 to 1000 rows, or request 1 to 20 simulated events on a simulation site. Inspect each CSV row result. |
| events/stream, events/adapters/status | GET SSE stream or adapter configuration status. Supply Last-Event-ID for recovery. |
| alarms, alarms/{id}, alarms/{id}/acknowledge | GET list and detail. Detail includes the `activation` instance. POST acknowledgement writes local metadata to the current uncleared activation only. A duplicate, cleared or historical activation returns 409. |
| metrics/overview, metrics/floods, metrics/chattering, metrics/bad-actors | GET site analytics with a rolling hours parameter. |
| assets, assets/graph, assets/{id}/relationships | GET registry, graph or one asset's evidence. |
| predictions/chattering, predictions/next-alarm, predictions/equipment | POST observed cadence with tag_name, asset_id and site_id. GET experimental ranking with current_alarm_type, or compare asset counts over two periods. |
| models/registry, models/drift, models/evaluation | GET artifact status, feedback indicators or restricted research results. |
| incidents, investigations, feedback | GET or POST records. PATCH incidents/{id} updates status, ownership or summary. |
| simulations/what-if | POST hours, site_id, exclude_tags, min_on_delay_seconds and suppress_chattering_window_minutes. Historical comparison only. |
| reports/shift, reports/shift/export | GET a rolling summary or CSV. Shift name is a label. |
| handovers | GET snapshots or POST a synchronous snapshot. POST handovers/jobs for a background job and GET handovers/jobs/{id} for status. POST handovers/{id}/approve from another reviewer. |
| rationalization | GET or POST proposals. PATCH rationalization/{id} records a controlled decision. |
| notifications, preferences | GET notifications, POST notifications/{id}/read and POST preferences with an array of muted categories. Critical notices remain visible. |
| policies, documents, sites | GET policies. Admin POST to change thresholds, add approved text or create a site. |
| audit-logs, system | GET role-filtered history and health metrics. Outside this prefix, /metrics requires audit permission. /health/live and /health/ready are public. |

## Input and errors

Use the [event dictionary](DATA_DICTIONARY.md). Send the same site in the body and query. Duplicate source IDs return DUPLICATE_IGNORED with the original ID. An invalid event can return 422 with a quarantine ID. Rejected payloads store validation metadata and source. CSV imports are per-row transactions, so repeat a partial upload with the same source IDs.

401 requires sign-in. For 403 check CSRF, origin, role and membership. A 404 can indicate an out-of-scope object. Reload on 409 before making a new decision. Split large requests on 413. Inspect 422 validation details. Back off on 429 and check readiness on 503. Do not blindly retry writes. Use the X-Request-ID response header when reporting errors.

## Additional routes under /api/v1

| Method and route | Contract |
| --- | --- |
| GET search?q=... | Match authorized asset names, incident titles and tags. Requires 2 to 80 characters and returns up to 12 rows. |
| POST auth/review-policy | Site admin sets the boolean engineer_review. Self-review is always prohibited. |
| POST auth/membership | Provide username, target_site and role. Use revoke for removal. The caller must administer both sites. |
| GET incidents?incident_id=... | Load the selected case within the authorized site. |
| POST models/sequence | Simulation administrator supplies version and reason. A null version disables estimates. Reselect a verified prior version to roll back. GET models/registry includes history for administrators. |
| POST simulations/what-if | Optional end with UTC offset, group_seconds, baseline_seconds and proposed_seconds. Historical results include priority counts, grouping and handling minutes. |

Alarm detail now returns up to 25 linked incidents. Asset relationships include first_activations for each registered one-hop neighbor in the requested hours. A positive lag_seconds means the relationship source activated first, a negative value means the target activated first, zero means equal source timestamps and null means insufficient observations. Event IDs and timestamps support review. The calculation does not establish causation or propagation.
