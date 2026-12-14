# Worker-facing operation

This page describes the operator-facing parts of Drishya: what a person sees,
what each action means and where the limits are. The application advises. It
does not operate plant equipment.

## Role-based navigation

The sidebar uses task groups and shows only what the role can use.

| Role | Sees |
|---|---|
| `operator` | My Workspace, Operate (Alarm Centre, Alarm Floods, Shift Handover, Notifications), Investigate (Incidents, Equipment, Incident Replay, Plant Assistant), Help |
| `supervisor` | Operator items plus Engineering and Administration groups |
| `engineer` | All groups, including Engineering and Data Health |
| `admin` | All groups |

`Settings` and `Data Health` are hidden from the operator role. The API still
checks permissions on every request, so a hidden link is not a security control.

## My Workspace

The home page answers three questions first:

1. **Where am I in the shift?** Shift name, current time and the last data
   update come from the session and the last successful request.
2. **What needs me now?** The *Needs Your Attention* section lists active
   alarms that no one has acknowledged. Priority comes from the plant record.
   The sort control switches between "Priority first" and "Waiting longest".
   Each row shows the tag, asset, message, plain-language age and the repeat
   count when the tag occurred more than once in the selected window.
3. **What can I do next?** Quick action buttons open critical alarms, repeated
   alarms, floods, incidents, equipment and shift handover.

Acknowledge uses two steps: the first press asks for confirmation and the
second press sends the request. The text under the list repeats the rule:
acknowledge is not clear, and clear is not incident resolution.

The analysis charts stay behind a *Show analytics* button. The operator role
starts with them hidden, so the first screen is small and fast.

## Alarm Centre

The alarm list keeps `ACTIVE`, acknowledged and `CLEARED` separate. Opening a
row shows:

- event identity, asset, console, category, state and provenance;
- the current activation with its own acknowledge action;
- linked incidents;
- *Suggested checks*: the approved procedure reference from the plant tag
  record, with its source named. When no procedure exists the panel says
  "No approved troubleshooting procedure is available for this alarm. Consult
  the shift supervisor."

## Equipment

`/equipment` finds equipment by name, asset ID or unit. It shows the asset
record, connected alarm tags with their priority and procedure reference,
related equipment as a plain list and the incident history. The visual graph
stays optional at `/asset-graph`.

## Connection and stale data

The header shows `Live` and the time of the last received data while the event
stream is connected. When the stream drops, a banner appears under the header:
the screen keeps the last data, names its time, and states that new alarms may
not be visible. Actions are not reported as successful before the backend
answers. A failed request shows an error panel with a Retry button.

## Help

`/help` holds the short guide: five common tasks, the words used in the
application, keyboard and screen-reader notes and the safety limits. A first
visit card on the home page points to it and can be dismissed.

## Data labels

Every screen keeps its data source visible: `SIMULATION`, `LIVE OPERATIONAL
DATA` or `HISTORICAL CASE DATA`. Historical records from the 2018 to 2020
workbook appear only in Historical Analytics and the Case Study page.

## What is not built yet

- A separate supervisor workspace page. Supervisors use the same workspace,
  the incident list and shift handover today.
- Roster-aware shift definitions. The shift shown is derived from the clock.
- Additional plant-approved languages. Text is plain English and ready for
  translation, but no second language file exists.
- Maintenance records. The equipment page shows them only when a source is
  configured; none is configured in this deployment.
- Real worker usability testing. The checks in this repository are automated
  and simulated; no industrial operator has tested the interface yet.
