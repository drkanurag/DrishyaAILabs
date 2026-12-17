# Industrial extension status

Status values: NOT_STARTED, IN_PROGRESS, IMPLEMENTED, TESTED, VERIFIED, BLOCKED.

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Master Alarm Database | IMPLEMENTED | `master_alarms`, `master_alarm_versions`; `/api/v1/master-alarms`; smoke test |
| 2 | Alarm philosophy (site-specific, versioned, approved) | IMPLEMENTED | `alarm_philosophy_versions`; `/api/v1/philosophy/*` |
| 3 | First-out correlation with evidence | IMPLEMENTED | `backend/services/correlation.py`; `/api/v1/analysis/correlate`; unit tests |
| 4 | Alarm shelving governance | IMPLEMENTED | `alarm_shelvings`; `/api/v1/shelvings/*`; unit tests |
| 5 | CMMS integration | BLOCKED | Interface only (`CmmsConnector`); no credentials or documented API in this environment |
| 6 | Industrial connector framework | IMPLEMENTED (file + read-only REST); BLOCKED (OPC UA, MQTT, historian, SCADA, DCS need hardware/access) | `backend/services/connectors.py`; `/api/v1/connectors` |
| 7 | Data quality and time sync | IMPLEMENTED | `backend/services/data_quality.py`; `/api/v1/analysis/data-quality`; unit tests |
| 8 | Alarm performance KPIs | IMPLEMENTED | `/api/v1/analysis/performance/*`; unit tests |
| 9 | SOP document governance | IMPLEMENTED | `sop_documents`; `/api/v1/sop-documents/*`; citation check; unit tests |
| 10 | Notification routing | IMPLEMENTED | `notification_routes`, `notification_deliveries`; `/api/v1/notification-routes`, `/notifications/enqueue`, routing test endpoint |
| 11 | Industrial cybersecurity | IMPLEMENTED (documentation + controls) | `docs/THREAT_MODEL.md`; existing auth, RLS, audit, secret checks |
| 12 | High availability / disaster recovery | IMPLEMENTED (documentation) | `docs/DISASTER_RECOVERY.md` |
| 13 | QR-based equipment lookup | IMPLEMENTED | `/equipment/[assetId]` |
| 14 | Management of Change | IMPLEMENTED | `alarm_change_proposals`; `/api/v1/change-proposals/*` |
| 15 | Controlled pilot programme | IMPLEMENTED (documentation) | `docs/PILOT_PLAN.md` |
| 16 | Final acceptance | IN_PROGRESS | All tests pass; real-world validation pending |

No integration is reported as operational unless it has been exercised against real credentials or plant data. Simulation results remain labelled as simulation.
