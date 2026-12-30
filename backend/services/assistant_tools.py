"""Read-only, allowlisted analytical tools for Drishya AI Assistant.

Every tool:
- derives `site_id` strictly from the authenticated actor session (never model args)
- validates/clamps arguments via Pydantic or strict bounds
- runs deterministic SQL/Python analytics via existing services
- returns JSON-safe results alongside verified `source_id` citations
"""

from __future__ import annotations

from typing import Any, Callable

from backend.core.database import get_conn
from backend.services import historical_analytics as ha
from backend.services.assistant_knowledge import (
    get_model_evaluation_payload,
    retrieve_knowledge,
)
from backend.services.sagd_import import dataset_status


TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "get_dataset_summary",
        "description": "Return active historical dataset revision, coverage window, and record counts for the authenticated site.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "get_historical_alarm_statistics",
        "description": "Return total alarms, unique tags, severity distribution, and evaporator group counts.",
        "parameters": {
            "type": "object",
            "properties": {
                "plant_area": {"type": "string", "enum": ["Evaporator", "Miscellaneous"]},
                "alarm_group": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
        },
    },
    {
        "type": "function",
        "name": "get_alarm_type_distribution",
        "description": "Return counts by the five alarm categories: Level, Flow, Pressure, Temperature, Others.",
        "parameters": {
            "type": "object",
            "properties": {
                "plant_area": {"type": "string", "enum": ["Evaporator", "Miscellaneous"]},
            },
        },
    },
    {
        "type": "function",
        "name": "get_alarm_tag_history",
        "description": "Return bounded chronological history, peak 60-second count, and repeat gaps for a single exact tag.",
        "parameters": {
            "type": "object",
            "properties": {
                "tag_name": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["tag_name"],
        },
    },
    {
        "type": "function",
        "name": "get_flood_summary",
        "description": "Return historical rolling 10-minute alarm flood episodes (>10 records). Monitoring coverage % is unavailable.",
        "parameters": {
            "type": "object",
            "properties": {
                "plant_area": {"type": "string", "enum": ["Evaporator", "Miscellaneous"]},
                "alarm_group": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
        },
    },
    {
        "type": "function",
        "name": "get_chattering_summary",
        "description": "Return observed 60-second repetition proxy tags (3+ same-tag records in 60s) and separate CHB label counts.",
        "parameters": {
            "type": "object",
            "properties": {
                "plant_area": {"type": "string", "enum": ["Evaporator", "Miscellaneous"]},
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "type": "function",
        "name": "get_top_problematic_tags",
        "description": "Return top repeated alarm tags with Pareto share percentages.",
        "parameters": {
            "type": "object",
            "properties": {
                "plant_area": {"type": "string", "enum": ["Evaporator", "Miscellaneous"]},
                "alarm_group": {"type": "string"},
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "type": "function",
        "name": "get_transition_probabilities",
        "description": "Return 5-category Markov transition probabilities (published vs chronological vs evaporator-only).",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "get_model_evaluation",
        "description": "Return verified chattering classification metrics, Decision Tree confusion matrix, flood research note, and next-alarm comparisons.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "get_kpi_status",
        "description": "Return the three primary business KPIs with formulas, targets, current results, and achievement status.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "get_project_definition",
        "description": "Search approved project definitions, case reconciliation (39 vs 38), ATD limitations, and data-gap explanations.",
        "parameters": {
            "type": "object",
            "properties": {"topic": {"type": "string"}},
            "required": ["topic"],
        },
    },
    {
        "type": "function",
        "name": "get_data_quality_report",
        "description": "Return active dataset revision metadata, duplicate/missing counts, and data-quality limitations.",
        "parameters": {"type": "object", "properties": {}},
    },
]

ALLOWED_TOOLS = {t["name"] for t in TOOL_DECLARATIONS}


def _clamp_area(value: Any) -> str | None:
    if value in {"Evaporator", "Miscellaneous"}:
        return str(value)
    return None


def _clamp_str(value: Any, max_len: int = 128) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    return s[:max_len] if s else None


def _clamp_date(value: Any) -> str | None:
    s = _clamp_str(value, 32)
    if not s:
        return None
    try:
        return ha._as_datetime(s).isoformat(sep=" ")
    except ValueError:
        return None


def _clamp_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _make_filter(db, site_id: str, args: dict[str, Any], revision_id: str | None) -> ha.Filter:
    return ha.Filter(
        site_id,
        start=_clamp_date(args.get("start")),
        end=_clamp_date(args.get("end")),
        tag=_clamp_str(args.get("tag_name")),
        alarm_group=_clamp_str(args.get("alarm_group"), 64),
        alarm_type=_clamp_str(args.get("alarm_type"), 32),
        plant_area=_clamp_area(args.get("plant_area")),
        revision_id=_clamp_str(revision_id, 64),
        postgres=db.conn.dialect.name == "postgresql",
    )


def execute_tool(
    name: str,
    arguments: dict[str, Any] | None,
    *,
    site_id: str,
    revision_id: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Execute one allowlisted read-only tool and return (payload, citations)."""
    if name not in ALLOWED_TOOLS:
        raise ValueError(f"Tool not permitted: {name}")
    args = arguments if isinstance(arguments, dict) else {}

    def _run_dataset_summary():
        with get_conn(site_id=site_id) as db:
            st = dataset_status(db, site_id)
        rev = st["historical"]["active_revision_id"] or "none"
        cite = {
            "source_id": f"DATASET:{rev}",
            "source_type": "DATASET",
            "reference_id": rev,
            "title": "Active Historical Dataset Status",
            "excerpt": (
                f"Revision {rev}: {st['historical']['records']} records, "
                f"{st['historical']['unique_tags']} tags, "
                f"{st['historical']['coverage_start']} to {st['historical']['coverage_end']}."
            ),
            "relevance_score": 1.0,
        }
        return st, [cite]

    def _run_stats():
        with get_conn(site_id=site_id) as db:
            f = _make_filter(db, site_id, args, revision_id)
            ov = ha.overview(db, f)
        scope = _clamp_area(args.get("plant_area")) or _clamp_str(args.get("alarm_group"), 64) or "Overall"
        cite = {
            "source_id": f"HISTORICAL:overview:{scope}",
            "source_type": "HISTORICAL",
            "reference_id": f"overview:{scope}",
            "title": f"Historical Overview ({scope})",
            "excerpt": (
                f"{ov['totals']['records']} observations across {ov['totals']['unique_tags']} tags "
                f"({ov['range']['first_at']} to {ov['range']['last_at']})."
            ),
            "relevance_score": 1.0,
        }
        return ov, [cite]

    def _run_types():
        with get_conn(site_id=site_id) as db:
            f = _make_filter(db, site_id, args, revision_id)
            ov = ha.overview(db, f)
        scope = _clamp_area(args.get("plant_area")) or "Overall"
        payload = {"scope": scope, "alarm_types": ov["alarm_types"], "range": ov["range"]}
        cite = {
            "source_id": f"HISTORICAL:types:{scope}",
            "source_type": "HISTORICAL",
            "reference_id": f"types:{scope}",
            "title": f"Alarm Category Distribution ({scope})",
            "excerpt": ", ".join(f"{t['alarm_type']}: {t['count']}" for t in ov["alarm_types"]),
            "relevance_score": 1.0,
        }
        return payload, [cite]

    def _run_tag_history():
        tag_name = _clamp_str(args.get("tag_name"), 128)
        if not tag_name:
            return {"error": "tag_name is required"}, []
        limit = _clamp_int(args.get("limit"), 25, 1, 50)
        with get_conn(site_id=site_id) as db:
            f = _make_filter(db, site_id, {}, revision_id)
            res = ha.tag_history(db, f, tag_name, limit=limit)
        if res["total"] == 0:
            return res, []
        cite = {
            "source_id": f"TAG:{tag_name}",
            "source_type": "HISTORICAL",
            "reference_id": tag_name,
            "title": f"Tag History: {tag_name}",
            "excerpt": (
                f"{tag_name}: {res['total']} observations, peak/60s={res['peak_60_second_count']}, "
                f"median gap={res['median_gap_seconds']}s."
            ),
            "relevance_score": 1.0,
        }
        return res, [cite]

    def _run_floods():
        with get_conn(site_id=site_id) as db:
            f = _make_filter(db, site_id, args, revision_id)
            fl = ha.floods(db, f, window_minutes=10, threshold=10, limit=15)
        cite = {
            "source_id": f"HISTORICAL:floods:{fl['rule']['scope'][:32]}",
            "source_type": "HISTORICAL",
            "reference_id": "floods",
            "title": "Rolling 10-Minute Flood Summary",
            "excerpt": (
                f"{fl['episode_count']} episodes (>10 alarms/10m), peak rolling={fl.get('peak_rolling_alarm_count', 0)}. "
                "Flood-time % unavailable (monitoring coverage unknown)."
            ),
            "relevance_score": 1.0,
        }
        return fl, [cite]

    def _run_chattering():
        limit = _clamp_int(args.get("limit"), 15, 1, 30)
        with get_conn(site_id=site_id) as db:
            f = _make_filter(db, site_id, args, revision_id)
            ch = ha.chattering(db, f, window_minutes=1, min_repeats=3, limit=limit)
        cite = {
            "source_id": "HISTORICAL:chattering-60s",
            "source_type": "HISTORICAL",
            "reference_id": "chattering-60s",
            "title": "60-Second Chattering Proxy Summary",
            "excerpt": (
                f"{ch['case_proxy_count']} tags meet 3+ records in 60s proxy; "
                "confirmed lifecycle chattering is unavailable."
            ),
            "relevance_score": 1.0,
        }
        return ch, [cite]

    def _run_top_tags():
        limit = _clamp_int(args.get("limit"), 10, 1, 25)
        with get_conn(site_id=site_id) as db:
            f = _make_filter(db, site_id, args, revision_id)
            tg = ha.tags(db, f, limit=limit, order="desc")
        scope = _clamp_area(args.get("plant_area")) or "Overall"
        cite = {
            "source_id": f"HISTORICAL:top-tags:{scope}",
            "source_type": "HISTORICAL",
            "reference_id": f"top-tags:{scope}",
            "title": f"Top Problematic Tags ({scope})",
            "excerpt": ", ".join(
                f"{t['tag_name']} ({t['count']})" for t in tg["tags"][:5]
            ),
            "relevance_score": 1.0,
        }
        return tg, [cite]

    def _run_markov():
        with get_conn(site_id=site_id) as db:
            mk = ha.markov(db, site_id, revision_id=revision_id)
        cite = {
            "source_id": "HISTORICAL:markov",
            "source_type": "HISTORICAL",
            "reference_id": "markov",
            "title": "Next Alarm Category Markov Analysis",
            "excerpt": (
                "Published workbook matrix vs chronological transitions (ties excluded). "
                "Operational predictions disabled."
            ),
            "relevance_score": 1.0,
        }
        return mk, [cite]

    def _run_model_eval():
        ev = get_model_evaluation_payload()
        cite = {
            "source_id": "REPORT:model-evaluation",
            "source_type": "MODEL_EVALUATION",
            "reference_id": ev.get("dataset_version") or "model-comparison",
            "title": "Verified Model Comparison Report",
            "excerpt": (
                "Grouped-by-tag validation (thr=0.50): Decision Tree recall 63.0%, specificity 77.8% "
                "(TP=87, FN=51, FP=723, TN=2,528). No model passed 90% recall & 70% specificity."
            ),
            "relevance_score": 1.0,
        }
        return ev, [cite]

    def _run_kpis():
        kpis = [
            {
                "id": "chattering-detection",
                "target": "Recall >= 90% with Specificity >= 70% guardrail",
                "current": "63.0% recall / 77.8% specificity (Decision Tree, grouped validation thr=0.50)",
                "status": "NOT_ACHIEVED",
            },
            {
                "id": "alarm-flood-reduction",
                "target": "25% fewer flood episodes per 1,000 monitored hours (<1% guideline)",
                "current": "Unavailable — verified monitoring coverage required",
                "status": "NOT_YET_MEASURABLE",
            },
            {
                "id": "next-alarm-category-accuracy",
                "target": ">= 75% accuracy beating majority and persistence baselines",
                "current": "66.4% Markov vs 66.4% persistence (presentation-reported)",
                "status": "NOT_ACHIEVED",
            },
        ]
        cite = {
            "source_id": "KPI:primary-three",
            "source_type": "KPI",
            "reference_id": "primary-three",
            "title": "Three Primary Business KPIs",
            "excerpt": (
                "Chattering detection: NOT_ACHIEVED. Alarm flood reduction: NOT_YET_MEASURABLE. "
                "Next alarm category accuracy: NOT_ACHIEVED."
            ),
            "relevance_score": 1.0,
        }
        return {"kpis": kpis}, [cite]

    def _run_definition():
        topic = _clamp_str(args.get("topic"), 200) or ""
        entries = retrieve_knowledge(topic, limit=4)
        cites = [
            {
                "source_id": e["source_id"],
                "source_type": "KNOWLEDGE",
                "reference_id": e["source_id"],
                "title": e["title"],
                "excerpt": e["excerpt"],
                "relevance_score": 1.0,
            }
            for e in entries
        ]
        return {"entries": entries}, cites

    def _run_dq():
        with get_conn(site_id=site_id) as db:
            rev = db.execute(
                """SELECT r.import_id, r.dataset_version, r.status, r.source_rows,
                          r.imported_rows, r.rejected_rows, r.duplicate_rows,
                          r.coverage_start, r.coverage_end
                   FROM dataset_revisions r
                   JOIN dataset_active a
                     ON a.site_id=r.site_id AND a.active_import_id=r.import_id
                   WHERE r.site_id=:p0""",
                (site_id,),
            ).fetchone()
        limitations = [
            "Source timezone unknown (timestamps kept naive).",
            "ATD unit unverified and post-event (leakage if used for advance prediction).",
            "Monitoring coverage unknown; % monitored time in flood unavailable.",
            "Labelled CHB sheets lack timestamps and cannot join 1:1 to observation rows.",
            "4,049 exact training duplicates and 1,485 overlapping test rows.",
        ]
        cite = {
            "source_id": "DATA_QUALITY:active",
            "source_type": "DATA_QUALITY",
            "reference_id": rev["import_id"] if rev else "none",
            "title": "Active Dataset Data Quality Report",
            "excerpt": " ".join(limitations[:3]),
            "relevance_score": 1.0,
        }
        return {
            "active_revision": dict(rev) if rev else None,
            "limitations": limitations,
        }, [cite]

    dispatch: dict[str, Callable[[], tuple[dict[str, Any], list[dict[str, Any]]]]] = {
        "get_dataset_summary": _run_dataset_summary,
        "get_historical_alarm_statistics": _run_stats,
        "get_alarm_type_distribution": _run_types,
        "get_alarm_tag_history": _run_tag_history,
        "get_flood_summary": _run_floods,
        "get_chattering_summary": _run_chattering,
        "get_top_problematic_tags": _run_top_tags,
        "get_transition_probabilities": _run_markov,
        "get_model_evaluation": _run_model_eval,
        "get_kpi_status": _run_kpis,
        "get_project_definition": _run_definition,
        "get_data_quality_report": _run_dq,
    }
    return dispatch[name]()
