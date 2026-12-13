# Release gates and product roadmap

| Priority | Work remaining | Evidence needed for release |
| --- | --- | --- |
| Before a plant pilot | Restore a production-sized backup, review every membership, isolate service identities and centralize audit retention. | Successful restore, role matrix and rollback rehearsal with the site's data owner. |
| Before larger deployments | Profile indexed time windows, implement rollups, retention and pruning with cursor expiry, and test the lease-based recovery path at larger scale. | Multi-worker failover and high-rate reconnect tests, plus p95 measurements on representative traffic. |
| Before connecting a source | Agree a read-only bridge, authorized tag map, identity, clock quality, ordering and maintenance windows. | Commissioning in an isolated network, including disconnect and stale-data tests. |
| Before stronger recommendations | Add reviewed cause and conflicting-evidence labels, feedback provenance, approved document versioning and a retrieval relevance set. | Independent review of false citations, unsupported claims and cross-site isolation. |
| Before predictive alerts | Collect actual future bursts and equipment outcomes. Set costs with operators. Extend simulation rollback to independently reviewed production artifacts and monitor calibration. | Prospective gains over rules and persistence, adequate specificity, useful lead time and an acceptable alert budget. |
| Workflow expansion | Add roster-aware shifts, more complete comparative reports, saved scenarios, accessible graph alternatives and site-wide identity administration. | Operator acceptance, accessibility and tablet testing across shifts. |

The application remains an advisory workspace. No roadmap stage authorizes automatic changes to plant controls.
