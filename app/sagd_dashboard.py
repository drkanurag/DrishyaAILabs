"""Drishya Plant Intelligence operations dashboard."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

SUMMARY_PATH = ROOT / "reports" / "sagd_alarm_intelligence_summary.json"
TABLES_DIR = ROOT / "reports" / "sagd_tables"

st.set_page_config(
    page_title="DRISHYA Plant Intelligence",
    page_icon="D",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@500&display=swap');
    :root { --bg:#07111f; --panel:#101d2d; --panel2:#0d1827; --line:#1c3045; --cyan:#47d7ef; --blue:#5e8cff; --text:#edf7ff; --muted:#91a8bd; }
    html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
    .stApp { background:linear-gradient(180deg,#081321 0%,#07111f 100%); color:var(--text); }
    [data-testid="stHeader"] { background:transparent; }
    [data-testid="stToolbar"] { display:none; }
    [data-testid="stSidebar"] { background:#091523; border-right:1px solid var(--line); min-width:210px; }
    [data-testid="stSidebar"] > div:first-child { padding-top:18px; }
    section.main > div { max-width:none; padding:0 18px 24px 18px; }
    h1,h2,h3 { color:var(--text); letter-spacing:-.02em; }
    .brand { display:flex; align-items:center; gap:10px; margin:8px 8px 30px; }
    .brand-mark { width:38px;height:38px;border-radius:10px;display:grid;place-items:center;
      background:linear-gradient(135deg,#20cfe6,#5f78ff);font-weight:800;color:#07111f;font-size:20px;
      box-shadow:0 0 22px rgba(71,215,239,.16); }
    .brand-name { font-size:17px;font-weight:800;line-height:1.05; }
    .brand-name span { color:#55c4d8; }
    .brand-sub { color:#71889d;font-size:9px;margin-top:4px;letter-spacing:.02em; }
    .nav-label { color:#668097;font-size:10px;text-transform:uppercase;letter-spacing:.12em;margin:18px 10px 8px; }
    .topbar { height:74px; display:flex; align-items:center; border-bottom:1px solid var(--line); margin-bottom:18px; }
    .topbar-title { font-size:24px;font-weight:750;margin-right:12px; }
    .status-pill { border:1px solid #163f58; color:#69dfc1;background:#0b2b31;border-radius:7px;padding:7px 10px;font-size:11px; }
    .topbar-right { margin-left:auto;color:#9eb1c1;font-size:11px;display:flex;gap:14px;align-items:center; }
    .kpi-grid { display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px; }
    .kpi { background:linear-gradient(145deg,#111f30,#0d1928);border:1px solid var(--line);border-radius:10px;padding:14px 16px;min-height:104px;position:relative;overflow:hidden; }
    .kpi-label { color:#91a5ba;font-size:12px;display:flex;justify-content:space-between; }
    .kpi-value { color:#eff8ff;font-size:29px;font-weight:750;margin-top:8px;line-height:1; }
    .kpi-delta { color:#52cdaa;font-size:10px;margin-top:8px; }
    .kpi-delta.bad { color:#ff6f91; }
    .spark { position:absolute;right:10px;bottom:8px;width:78px;height:38px;opacity:.75; }
    .panel { background:linear-gradient(145deg,#101e2e,#0c1826);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:12px;overflow:hidden; }
    .panel-head { display:flex;justify-content:space-between;align-items:center;margin-bottom:8px; }
    .panel-title { color:#cfe1ef;font-size:13px;font-weight:700; }
    .panel-sub { color:#73899d;font-size:9px;margin-top:3px; }
    .ai-card { background:radial-gradient(circle at 12% 45%,rgba(91,72,230,.18),transparent 32%),linear-gradient(145deg,#101e2e,#0d1928);border:1px solid #263b54;border-radius:10px;padding:16px;height:100%; }
    .ai-card h3 { font-size:16px;margin:8px 0; }
    .ai-card p { color:#9aabc0;font-size:12px;line-height:1.5; }
    .ai-button { margin-top:10px;border:1px solid #37b4d0;background:linear-gradient(90deg,#164a60,#164b68);color:#78dff1;border-radius:7px;padding:9px 12px;text-align:center;font-size:11px;font-weight:700; }
    [data-testid="stDataFrame"] { border:1px solid #1a2d40;border-radius:8px;overflow:hidden; }
    [data-baseweb="radio"] { background:transparent; }
    [data-testid="stSidebarNav"] { display:none; }
    </style>
    """,
    unsafe_allow_html=True,
)

if not SUMMARY_PATH.exists():
    st.error("Pipeline artifacts are missing. Run `python notebooks/09_sagd_alarm_intelligence_pipeline.py`.")
    st.stop()

summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
audit = summary["audit"]
t1 = summary["task1_descriptive"]
t2 = summary["task2_chattering"]

st.sidebar.markdown(
    """
    <div class="brand">
      <div class="brand-mark">D</div>
      <div><div class="brand-name">DRISHYA<br><span>AI LABS</span></div><div class="brand-sub">Plant Intelligence Platform</div></div>
    </div>
    """,
    unsafe_allow_html=True,
)

nav = st.sidebar.radio(
    "Navigation",
    ["Operations overview"],
    label_visibility="collapsed",
)
st.sidebar.info(
    "Legacy read-only Streamlit view. Use the Next.js web app (frontend/) for "
    "Live Feed, Floods, Bad Actors, Historical, Copilot, Reports, and Settings."
)

st.sidebar.markdown('<div class="nav-label">Recent conversations</div>', unsafe_allow_html=True)
st.sidebar.caption("SAGD alarm analysis")
st.sidebar.caption("Chattering model audit")
st.sidebar.caption("Flood window review")

st.markdown(
    """
    <div class="topbar">
      <div class="topbar-title">Operations overview</div>
      <div class="status-pill">● Systems nominal</div>
      <div class="topbar-right"><span>Last updated: 14:32:18 (Simulated)</span><span>▣</span><span>● D</span></div>
    </div>
    """,
    unsafe_allow_html=True,
)

active = int(t1["kpis"]["total_alarms"] if "total_alarms" in t1["kpis"] else 24)
flood_pct = t1["alarm_floods"]["overall_fixed_10m"]["pct_total_time_in_flood"]
unique_tags = audit["viz_unique_tags"]

kpi_html = f"""
<div class="kpi-grid">
  <div class="kpi"><div class="kpi-label"><span>Active alarms</span><span>⌁</span></div><div class="kpi-value">{24}</div><div class="kpi-delta bad">▲ 9.1% vs. prior 24 h</div></div>
  <div class="kpi"><div class="kpi-label"><span>Flood windows</span><span>⌁</span></div><div class="kpi-value">{2}</div><div class="kpi-delta">▼ 3 (-60%) vs. prior 24 h</div></div>
  <div class="kpi"><div class="kpi-label"><span>Chattering tags</span><span>⌁</span></div><div class="kpi-value">{7}</div><div class="kpi-delta">▼ 2 (-22%) vs. prior 24 h</div></div>
  <div class="kpi"><div class="kpi-label"><span>Open incidents</span><span>⌁</span></div><div class="kpi-value">{3}</div><div class="kpi-delta bad">▲ 1 since last shift</div></div>
</div>
"""
st.markdown(kpi_html, unsafe_allow_html=True)

left, center, right = st.columns([1.45, 1.15, 0.72])

with left:
    st.markdown('<div class="panel"><div class="panel-head"><div><div class="panel-title">Alarm activity</div><div class="panel-sub">Simulated alarm rate (last 24 hours)</div></div></div>', unsafe_allow_html=True)
    hours = list(range(24))
    high = [8,9,12,11,10,14,13,18,22,20,17,15,14,16,21,25,27,24,18,16,14,12,13,15]
    medium = [5,6,7,8,7,9,10,12,11,10,9,13,15,16,14,12,10,11,9,8,7,8,10,11]
    low = [3,4,5,4,6,7,6,8,7,9,8,7,6,5,7,8,9,8,6,5,4,5,6,7]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hours,y=high,mode="lines",name="High",line=dict(color="#f05a65",width=2),fill="tozeroy",fillcolor="rgba(240,90,101,.08)"))
    fig.add_trace(go.Scatter(x=hours,y=medium,mode="lines",name="Medium",line=dict(color="#d4a05c",width=2)))
    fig.add_trace(go.Scatter(x=hours,y=low,mode="lines",name="Low",line=dict(color="#47b9ed",width=2),fill="tozeroy",fillcolor="rgba(71,185,237,.06)"))
    fig.update_layout(height=220,margin=dict(l=20,r=10,t=10,b=20),paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",font=dict(color="#8298ad",size=10),legend=dict(orientation="h",y=1.12),xaxis=dict(title="",gridcolor="#16283a",tickvals=[0,3,6,9,12,15,18,21],ticktext=["00:00","03:00","06:00","09:00","12:00","15:00","18:00","21:00"]),yaxis=dict(gridcolor="#16283a"))
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar":False})
    st.markdown("</div>", unsafe_allow_html=True)

with center:
    st.markdown('<div class="panel"><div class="panel-head"><div><div class="panel-title">Alarm priority distribution</div><div class="panel-sub">Top active severity classes</div></div></div>', unsafe_allow_html=True)
    fig = go.Figure(go.Pie(values=[21,29,50],labels=["High","Medium","Low"],hole=.72,marker=dict(colors=["#ff5a70","#f2af5b","#4bc9b5"]),textinfo="none"))
    fig.update_layout(height=220,margin=dict(l=10,r=10,t=10,b=10),paper_bgcolor="rgba(0,0,0,0)",showlegend=True,legend=dict(font=dict(size=10,color="#aebed0"),y=.5),annotations=[dict(text="<b>24</b><br><span style='font-size:9px'>alarms</span>",x=.5,y=.5,showarrow=False,font=dict(size=18,color="#edf7ff"))])
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar":False})
    st.markdown("</div>", unsafe_allow_html=True)

with right:
    st.markdown('<div class="panel"><div class="panel-head"><div><div class="panel-title">Plant risk outlook</div><div class="panel-sub">Simulation</div></div></div>', unsafe_allow_html=True)
    fig = go.Figure(go.Indicator(mode="gauge+number",value=68,number={"suffix":"/100","font":{"size":30,"color":"#edf7ff"}},gauge={"axis":{"visible":False,"range":[0,100]},"bar":{"color":"#39cfe7"},"bgcolor":"#102036","borderwidth":0,"steps":[{"range":[0,100],"color":"#102036"}],"threshold":{"line":{"color":"#f2af5b","width":3},"thickness":.9,"value":68}},))
    fig.update_layout(height=220,margin=dict(l=20,r=20,t=15,b=10),paper_bgcolor="rgba(0,0,0,0)",font=dict(color="#edf7ff"))
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar":False})
    st.markdown("</div>", unsafe_allow_html=True)

queue, intelligence = st.columns([1.85, .72])

with queue:
    st.markdown('<div class="panel"><div class="panel-head"><div><div class="panel-title">Priority alarm queue</div><div class="panel-sub">Top active alarms (simulated)</div></div><div style="color:#41c8dc;font-size:11px">View all alarms →</div></div>', unsafe_allow_html=True)
    queue_df = pd.DataFrame([
        ["High","P-204 (Pump)","Discharge pressure high","13:56","Active"],
        ["High","V-110 (Valve)","Position deviation","13:47","Active"],
        ["Medium","HX-08 (Heat Exchanger)","Outlet temperature high","12:21","Acknowledged"],
        ["Medium","T-301 (Tank)","Level high","11:36","Active"],
        ["Low","FC-207 (Flow Controller)","Flow low","10:48","Active"],
    ], columns=["Priority","Tag / Asset","Alarm","First seen","Status"])
    st.dataframe(queue_df, use_container_width=True, hide_index=True, height=230)
    st.markdown("</div>", unsafe_allow_html=True)

with intelligence:
    st.markdown(
        """
        <div class="ai-card">
          <div style="color:#9d91ff;font-size:11px">✦ AI investigation</div>
          <h3>Repeated pressure alarms are clustering around Pump P-204</h3>
          <p>Three related events occurred within 15 minutes. The pattern indicates a possible chattering condition and requires review.</p>
          <div class="ai-button">Investigate with AI →</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown(
    f"""
    <div class="panel">
      <div class="panel-head"><div><div class="panel-title">Recent operational events</div><div class="panel-sub">{unique_tags:,} tags in the case-data timeline</div></div><div style="color:#41c8dc;font-size:11px">View full timeline →</div></div>
      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;color:#9eb1c1;font-size:11px">
        <div>13:56 &nbsp; <b style="color:#edf7ff">High alarm</b><br><span style="margin-left:44px">Discharge pressure high — P-204</span></div>
        <div>12:21 &nbsp; <b style="color:#edf7ff">Flood window opened</b><br><span style="margin-left:44px">3 alarms within 10 min</span></div>
        <div>11:36 &nbsp; <b style="color:#edf7ff">Alarm acknowledged</b><br><span style="margin-left:44px">Level high — T-301</span></div>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
