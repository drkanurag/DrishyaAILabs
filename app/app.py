import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.figure_factory as ff
import plotly.graph_objects as go
import streamlit as st

from src.alarm_pipeline import (
    clean_alarm_data,
    engineer_features,
    get_feature_importance,
    load_model,
    predict_alarm_severity,
    resolve_project_paths,
    RISK_WEIGHTS,
    SEVERITY_ORDER as PIPELINE_SEVERITY_ORDER,
)

# ─────────────────────────────────────────────
# Page config
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="Drishya | Alarm Intelligence",
    page_icon="🚨",
    layout="wide",
    initial_sidebar_state="expanded",
)

COLORS = {
    "Critical": "#ff5370",
    "High": "#ffad5c",
    "Medium": "#ffd166",
    "Low": "#41d6bd",
}
SEVERITY_ORDER = ["Critical", "High", "Medium", "Low"]
PLOT_TEMPLATE = "plotly_dark"

# ─────────────────────────────────────────────
# 🎨 Full CSS — animations, glassmorphism, particle canvas, cards
# ─────────────────────────────────────────────
st.markdown(
    """
    <style>
    /* ═══ Google Fonts ═══ */
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

    /* ═══ CSS Variables ═══ */
    :root {
      --ink: #edf3ff;
      --muted: #8fa1bc;
      --panel: #111c2d;
      --line: rgba(158,180,213,.13);
      --accent: #6fe0d0;
      --accent-glow: rgba(65,214,189,.18);
      --bg-primary: #08111f;
      --bg-surface: rgba(20,34,53,.97);
      --bg-surface-hover: rgba(25,42,65,.97);
      --gradient-hero: linear-gradient(125deg,#131f30 5%,#0d1a2a 58%,#18243a);
      --radius-lg: 24px;
      --radius-md: 16px;
      --radius-sm: 12px;
      --shadow-card: 0 10px 30px rgba(0,0,0,.12);
      --shadow-card-hover: 0 18px 42px rgba(0,0,0,.2), 0 0 28px var(--accent-glow);
      --transition-smooth: cubic-bezier(.2,.8,.2,1);
    }

    /* ═══ Base ═══ */
    html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
    .stApp {
      background:
        radial-gradient(ellipse at 78% 0%, rgba(39,105,142,.18), transparent 38%),
        radial-gradient(ellipse at 20% 80%, rgba(98,107,236,.08), transparent 35%),
        var(--bg-primary);
      color: var(--ink);
    }
    [data-testid="stHeader"] { background: rgba(8,17,31,.82); backdrop-filter: blur(12px); }
    [data-testid="stSidebar"] {
      background: linear-gradient(180deg,#0e1a2a,#0a1422);
      border-right: 1px solid var(--line);
    }
    [data-testid="stSidebar"] > div:first-child { padding-top: 1.5rem; }
    h1,h2,h3 { font-family: 'Space Grotesk', sans-serif !important; letter-spacing: -.035em; }

    /* ═══ Particle Canvas (pure CSS) ═══ */
    .particle-field {
      position: fixed; inset: 0; z-index: 0; pointer-events: none; overflow: hidden;
    }
    .particle {
      position: absolute; border-radius: 50%;
      background: radial-gradient(circle, rgba(111,224,208,.35), transparent 70%);
      animation: particle-float linear infinite;
      will-change: transform, opacity;
    }
    .particle:nth-child(1) { width:4px; height:4px; left:12%; top:15%; animation-duration:22s; animation-delay:0s; opacity:.4; }
    .particle:nth-child(2) { width:6px; height:6px; left:28%; top:45%; animation-duration:18s; animation-delay:-4s; opacity:.3; }
    .particle:nth-child(3) { width:3px; height:3px; left:55%; top:25%; animation-duration:25s; animation-delay:-8s; opacity:.5; }
    .particle:nth-child(4) { width:5px; height:5px; left:72%; top:65%; animation-duration:20s; animation-delay:-2s; opacity:.25; }
    .particle:nth-child(5) { width:4px; height:4px; left:85%; top:35%; animation-duration:24s; animation-delay:-6s; opacity:.35; }
    .particle:nth-child(6) { width:7px; height:7px; left:40%; top:80%; animation-duration:19s; animation-delay:-10s; opacity:.2; }
    .particle:nth-child(7) { width:3px; height:3px; left:65%; top:10%; animation-duration:23s; animation-delay:-3s; opacity:.45; }
    .particle:nth-child(8) { width:5px; height:5px; left:8%; top:70%; animation-duration:21s; animation-delay:-7s; opacity:.3; }
    @keyframes particle-float {
      0%   { transform: translateY(0) translateX(0) scale(1); opacity: 0; }
      10%  { opacity: 1; }
      90%  { opacity: 1; }
      100% { transform: translateY(-100vh) translateX(40px) scale(.5); opacity: 0; }
    }

    /* ═══ Hero ═══ */
    .hero {
      position: relative; isolation: isolate; overflow: hidden;
      min-height: 350px; margin: .45rem 0 1.3rem; padding: 2rem 2.2rem;
      border: 1px solid rgba(255,255,255,.15); border-radius: var(--radius-lg);
      background: var(--gradient-hero); background-size: 180% 180%;
      animation: hero-color-drift 18s ease-in-out infinite alternate;
      box-shadow: 0 24px 70px rgba(0,0,0,.19);
    }
    .hero::before {
      content: ""; position: absolute; inset: -30%; z-index: -1;
      background:
        radial-gradient(ellipse at 72% 38%, rgba(67,231,215,.18), transparent 28%),
        radial-gradient(ellipse at 88% 76%, rgba(255,121,91,.19), transparent 28%),
        radial-gradient(ellipse at 54% 95%, rgba(98,107,236,.11), transparent 30%);
      filter: blur(12px);
      animation: ambient-drift 19s ease-in-out infinite alternate;
      pointer-events: none;
    }
    .hero-copy { position: relative; z-index: 2; max-width: 59%; padding-top: 1.2rem; }
    .eyebrow {
      display: inline-flex; align-items: center; gap: .5rem;
      color: #73e1d2; text-transform: uppercase; letter-spacing: .17em;
      font-size: .69rem; font-weight: 700;
    }
    .eyebrow::before {
      content: ""; width: 7px; height: 7px; border-radius: 50%;
      background: #65ead4; box-shadow: 0 0 15px #65ead4;
      animation: beacon 2.4s ease-in-out infinite;
    }
    .hero-title {
      font: 700 clamp(2.6rem,5.4vw,5.2rem)/.98 'Space Grotesk', sans-serif;
      letter-spacing: -.075em; margin: 1.15rem 0 .85rem; color: #f4f7fc; max-width: 700px;
    }
    .hero-title span { color: var(--accent); }
    .hero-sub { color: #9aacc4; font-size: .98rem; max-width: 440px; line-height: 1.65; }
    .hero-foot { display: flex; gap: .55rem; margin-top: 1.45rem; flex-wrap: wrap; }
    .hero-chip {
      color: #b9c9dc; border: 1px solid rgba(177,205,226,.2);
      background: rgba(15,29,46,.62); border-radius: 100px;
      padding: .38rem .72rem; font-size: .7rem; letter-spacing: .035em;
      backdrop-filter: blur(12px);
      animation: chip-enter .6s var(--transition-smooth) both;
    }
    .hero-chip:nth-child(1) { animation-delay: .2s; }
    .hero-chip:nth-child(2) { animation-delay: .35s; }
    .hero-chip:nth-child(3) { animation-delay: .5s; }

    /* ═══ Signal Orbs ═══ */
    .signal-field {
      position: absolute; z-index: 1; width: 48%; height: 100%;
      right: 0; top: 0; perspective: 850px; transform-style: preserve-3d;
    }
    .signal-orb {
      position: absolute; display: grid; place-items: center; border-radius: 50%;
      color: #071522; font: 700 .68rem 'DM Sans', sans-serif;
      letter-spacing: .02em; text-shadow: 0 1px 8px rgba(255,255,255,.4);
      border: 1px solid rgba(255,255,255,.48);
      box-shadow:
        inset -12px -16px 32px rgba(0,0,0,.17),
        inset 8px 8px 22px rgba(255,255,255,.35),
        0 14px 40px rgba(0,0,0,.24);
      transition: filter .6s var(--transition-smooth), transform .8s var(--transition-smooth), box-shadow .8s ease;
      cursor: default; will-change: transform;
    }
    .signal-orb:hover {
      animation-play-state: paused !important;
      filter: brightness(1.22) saturate(1.12);
      transform: scale(1.13) translateY(-6px);
      box-shadow: 0 0 56px rgba(127,233,226,.2), inset -12px -16px 32px rgba(0,0,0,.12),
        inset 8px 8px 22px rgba(255,255,255,.45), 0 22px 55px rgba(0,0,0,.28);
    }
    .orb-critical {
      width: clamp(65px,9vw,116px); aspect-ratio: 1; top: 26%; left: 26%;
      background: radial-gradient(circle at 33% 28%, #fff5f4 0, #ff9a99 14%, #ff536f 48%, #a62556 100%);
      box-shadow: 0 0 48px rgba(255,83,112,.3), inset -12px -16px 32px rgba(0,0,0,.17), inset 8px 8px 22px rgba(255,255,255,.4);
      animation: orb-critical-drift 9s cubic-bezier(.45,0,.55,1) infinite; animation-delay: -2s;
    }
    .orb-high {
      width: clamp(48px,6.3vw,82px); aspect-ratio: 1; top: 58%; left: 58%;
      background: radial-gradient(circle at 30% 28%, #fff8e8 0, #ffd995 15%, #ffad5c 50%, #b45636 100%);
      animation: orb-high-drift 8s ease-in-out infinite; animation-delay: -4s;
    }
    .orb-medium {
      width: clamp(37px,4.8vw,62px); aspect-ratio: 1; top: 17%; left: 67%;
      background: radial-gradient(circle at 32% 25%, #fffce8 0, #fff0a0 17%, #ffd166 55%, #a87935 100%);
      animation: orb-medium-drift 10s ease-in-out infinite; animation-delay: -1s;
    }
    .orb-low {
      width: clamp(58px,7vw,94px); aspect-ratio: 1; top: 63%; left: 19%;
      background: radial-gradient(circle at 32% 25%, #f0fffc 0, #a5fff0 18%, #41d6bd 55%, #16847d 100%);
      animation: orb-low-drift 9.5s ease-in-out infinite; animation-delay: -3.2s;
    }
    .orb-small {
      width: clamp(18px,2vw,28px); aspect-ratio: 1; top: 45%; left: 78%;
      background: radial-gradient(circle at 32% 25%, #fff 0, #a7e8ff 22%, #62aefa 58%, #3656a5 100%);
      animation: orb-small-drift 7s ease-in-out infinite; animation-delay: -5s;
    }
    .orb-halo {
      position: absolute; width: clamp(135px,19vw,245px); aspect-ratio: 1; border-radius: 50%;
      top: 34%; left: 39%; border: 1px solid rgba(112,229,216,.22);
      box-shadow: 0 0 65px rgba(75,217,200,.1), inset 0 0 55px rgba(75,217,200,.07);
      animation: halo-breathe 8s cubic-bezier(.45,0,.55,1) infinite;
    }
    .orb-halo::before, .orb-halo::after {
      content: ""; position: absolute; inset: 13%; border: 1px solid rgba(112,229,216,.15); border-radius: 50%;
    }
    .orb-halo::after { inset: 28%; border-color: rgba(112,229,216,.12); }

    /* ═══ Keyframes ═══ */
    @keyframes orb-critical-drift { 0%,100% { transform: translate3d(0,0,20px) rotateY(-9deg) rotateZ(-3deg); } 33% { transform: translate3d(13px,-12px,36px) rotateY(10deg) rotateZ(2deg); } 68% { transform: translate3d(-8px,8px,28px) rotateY(-4deg) rotateZ(-1deg); } }
    @keyframes orb-high-drift { 0%,100% { transform: translate3d(0,0,18px) rotateY(10deg); } 45% { transform: translate3d(-14px,-15px,35px) rotateY(-12deg); } 76% { transform: translate3d(7px,5px,26px) rotateY(7deg); } }
    @keyframes orb-medium-drift { 0%,100% { transform: translate3d(0,0,26px) rotateZ(0deg); } 50% { transform: translate3d(-9px,17px,40px) rotateZ(8deg); } }
    @keyframes orb-low-drift { 0%,100% { transform: translate3d(0,0,15px) rotateY(-7deg); } 38% { transform: translate3d(11px,-12px,35px) rotateY(8deg); } 73% { transform: translate3d(-7px,7px,24px) rotateY(-3deg); } }
    @keyframes orb-small-drift { 0%,100% { transform: translate3d(0,0,12px) scale(.94); } 50% { transform: translate3d(9px,-18px,28px) scale(1.08); } }
    @keyframes halo-breathe { 0%,100% { transform: scale(.93) rotate(-7deg); opacity: .54; } 50% { transform: scale(1.08) rotate(10deg); opacity: .92; } }
    @keyframes ambient-drift { 0% { transform: translate3d(-2%,1%,0) scale(.95); opacity: .72; } 100% { transform: translate3d(3%,-2%,0) scale(1.08); opacity: 1; } }
    @keyframes hero-color-drift { 0% { background-position: 0% 45%; } 100% { background-position: 100% 55%; } }
    @keyframes beacon { 0%,100% { opacity: 1; box-shadow: 0 0 15px #65ead4; } 50% { opacity: .55; box-shadow: 0 0 5px #65ead4; } }

    /* ═══ Card Entry Animation (staggered) ═══ */
    @keyframes card-enter {
      from { opacity: 0; transform: translateY(22px) scale(.97); }
      to   { opacity: 1; transform: translateY(0) scale(1); }
    }
    @keyframes panel-enter {
      from { opacity: 0; transform: translateY(10px); }
      to   { opacity: 1; transform: translateY(0); }
    }
    @keyframes chip-enter {
      from { opacity: 0; transform: translateX(-12px); }
      to   { opacity: 1; transform: translateX(0); }
    }
    @keyframes fade-up {
      from { opacity: 0; transform: translateY(18px); }
      to   { opacity: 1; transform: translateY(0); }
    }
    @keyframes shimmer {
      0%   { background-position: -200% 0; }
      100% { background-position: 200% 0; }
    }
    @keyframes glow-pulse {
      0%, 100% { box-shadow: 0 0 8px var(--accent-glow); }
      50%      { box-shadow: 0 0 22px rgba(65,214,189,.3); }
    }
    @keyframes number-pop {
      0%   { transform: scale(.8); opacity: 0; }
      60%  { transform: scale(1.08); }
      100% { transform: scale(1); opacity: 1; }
    }
    @keyframes border-glow {
      0%, 100% { border-color: rgba(111,224,208,.15); }
      50%      { border-color: rgba(111,224,208,.4); }
    }

    /* ═══ Live Pill ═══ */
    .live-pill {
      display: inline-block; padding: .35rem .7rem; border-radius: 99px;
      color: #7be3d2; background: rgba(65,214,189,.1);
      border: 1px solid rgba(65,214,189,.22); font-size: .76rem;
      animation: glow-pulse 3s ease-in-out infinite;
    }

    /* ═══ Metric Cards (glassmorphism) ═══ */
    .metric-card {
      background: linear-gradient(145deg, var(--bg-surface), rgba(15,26,42,.97));
      border: 1px solid var(--line); border-radius: var(--radius-md);
      padding: 1.1rem 1.15rem; min-height: 124px;
      box-shadow: var(--shadow-card);
      backdrop-filter: blur(8px);
      animation: card-enter .55s var(--transition-smooth) both;
      transition: transform .4s var(--transition-smooth), border-color .4s ease, box-shadow .4s ease;
    }
    .metric-card:hover {
      transform: translateY(-5px);
      border-color: rgba(111,224,208,.32);
      box-shadow: var(--shadow-card-hover);
    }
    .mc-1 { animation-delay: .05s; }
    .mc-2 { animation-delay: .12s; }
    .mc-3 { animation-delay: .19s; }
    .mc-4 { animation-delay: .26s; }
    .metric-label { color: #91a3bd; font-size: .78rem; letter-spacing: .04em; text-transform: uppercase; }
    .metric-value {
      color: #f3f7ff; font: 600 1.75rem 'Space Grotesk', sans-serif;
      margin: .4rem 0 .1rem;
      animation: number-pop .5s var(--transition-smooth) both;
    }
    .metric-hint { color: #71849f; font-size: .78rem; }
    .metric-icon { font-size: 1.4rem; float: right; margin-top: -2px; opacity: .65; }

    /* ═══ Section Headers ═══ */
    .section-kicker {
      color: #7e94b1; font-size: .75rem; font-weight: 700;
      letter-spacing: .14em; text-transform: uppercase;
      margin: .5rem 0 .8rem;
      animation: fade-up .5s var(--transition-smooth) both;
    }
    .section-title {
      font: 600 1.5rem 'Space Grotesk', sans-serif; color: var(--ink);
      margin: .2rem 0 .6rem; letter-spacing: -.03em;
      animation: fade-up .5s var(--transition-smooth) .1s both;
    }

    /* ═══ Glass Panel ═══ */
    .glass-panel {
      background: rgba(17,28,45,.85); backdrop-filter: blur(16px);
      border: 1px solid var(--line); border-radius: var(--radius-md);
      padding: 1.4rem; margin: .6rem 0;
      animation: card-enter .5s var(--transition-smooth) both;
    }

    /* ═══ About / Info Cards ═══ */
    .info-card {
      background: linear-gradient(145deg, rgba(20,34,53,.95), rgba(12,22,36,.95));
      border: 1px solid var(--line); border-radius: var(--radius-md);
      padding: 1.3rem 1.4rem; margin: .5rem 0;
      animation: card-enter .5s var(--transition-smooth) both;
      transition: border-color .4s ease, box-shadow .4s ease;
    }
    .info-card:hover {
      border-color: rgba(111,224,208,.25);
      box-shadow: 0 12px 35px rgba(0,0,0,.15);
    }
    .info-card h4 {
      font-family: 'Space Grotesk', sans-serif !important;
      color: var(--accent); margin: 0 0 .5rem; font-size: 1.05rem;
    }
    .info-card p { color: #9aacc4; font-size: .88rem; line-height: 1.6; margin: 0; }
    .info-card .icon { font-size: 1.8rem; margin-bottom: .5rem; }

    /* ═══ Stat Badge ═══ */
    .stat-badge {
      display: inline-flex; align-items: center; gap: .4rem;
      background: rgba(65,214,189,.08); border: 1px solid rgba(65,214,189,.2);
      border-radius: 99px; padding: .3rem .7rem; font-size: .75rem;
      color: var(--accent); font-weight: 600;
      animation: border-glow 4s ease-in-out infinite;
    }

    /* ═══ Tabs & Buttons ═══ */
    div[data-testid="stTabs"] button { color: #95a7c1; transition: color .35s ease, background-color .35s ease; }
    div[data-testid="stTabs"] button[aria-selected="true"] { color: #6ee2d2; }
    div[data-testid="stTabs"] [role="tabpanel"] { animation: panel-enter .48s var(--transition-smooth) both; }
    div[data-testid="stFormSubmitButton"] button, .stButton button {
      border-radius: 10px; border: 1px solid rgba(76,218,198,.45);
      background: linear-gradient(100deg,#187f82,#236ba0); color: white; font-weight: 700;
      transition: all .3s ease;
    }
    div[data-testid="stFormSubmitButton"] button:hover, .stButton button:hover {
      border-color: #73ead8; color: white;
      box-shadow: 0 0 22px var(--accent-glow);
      transform: translateY(-1px);
    }

    /* ═══ Data Table ═══ */
    [data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: var(--radius-sm); overflow: hidden; }

    /* ═══ Misc ═══ */
    .note { color: #8498b4; font-size: .82rem; }
    .mono { font-family: 'JetBrains Mono', monospace; font-size: .82rem; }
    .divider { height: 1px; background: var(--line); margin: 1.5rem 0; }
    .glow-text { color: var(--accent); text-shadow: 0 0 18px rgba(111,224,208,.3); }

    /* ═══ Responsive ═══ */
    @media(max-width:850px) {
      .hero { min-height: 400px; padding: 1.5rem; }
      .hero-copy { max-width: 100%; padding-top: 0; }
      .hero-title { max-width: 75%; }
      .signal-field { width: 100%; height: 56%; top: 42%; opacity: .68; }
      .hero-sub { max-width: 60%; }
    }
    @media(max-width:560px) {
      .hero { min-height: 390px; padding: 1.2rem; }
      .hero-title { max-width: 100%; font-size: 2.65rem; }
      .hero-copy { padding-top: .35rem; }
      .hero-sub { max-width: 100%; font-size: .88rem; }
      .signal-field { top: 46%; height: 54%; width: 100%; opacity: .58; }
      .hero-foot { margin-top: .8rem; }
      .hero-chip { font-size: .62rem; }
    }
    @media(prefers-reduced-motion:reduce) {
      *, *::before, *::after {
        scroll-behavior: auto !important;
        animation-duration: .01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: .01ms !important;
      }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Particle field background
st.markdown(
    """
    <div class="particle-field" aria-hidden="true">
      <div class="particle"></div><div class="particle"></div>
      <div class="particle"></div><div class="particle"></div>
      <div class="particle"></div><div class="particle"></div>
      <div class="particle"></div><div class="particle"></div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────
# Data & model loading
# ─────────────────────────────────────────────
paths = resolve_project_paths()
data_path = paths["root"] / "data" / "raw_alarm_data.csv"
model_path = paths["model"]

if not data_path.exists():
    st.error("Alarm data was not found. Generate it with `python data/generate_alarm_data.py`.")
    st.stop()
if not model_path.exists():
    st.error("The trained model was not found. Train it with `python notebooks/04_model_training.py`.")
    st.stop()


@st.cache_data(show_spinner=False)
def load_alarm_data(path: str, modified: float) -> pd.DataFrame:
    del modified
    alarms = clean_alarm_data(pd.read_csv(path))
    alarms["Timestamp"] = pd.to_datetime(alarms["Timestamp"], errors="coerce")
    return alarms.dropna(subset=["Timestamp"])


@st.cache_resource(show_spinner=False)
def load_alarm_model(path: str, modified: float):
    del modified
    return load_model(path)


data = load_alarm_data(str(data_path), data_path.stat().st_mtime)
model = load_alarm_model(str(model_path), model_path.stat().st_mtime)

# ─────────────────────────────────────────────
# Sidebar
# ─────────────────────────────────────────────
st.sidebar.markdown(
    """
    <div style="padding:.25rem 0 1.2rem">
      <div style="font:700 1.15rem 'Space Grotesk',sans-serif;color:#f1f6ff">◈ DRISHYA <span style="color:#58d9ca">AI</span></div>
      <div style="color:#8295af;font-size:.78rem;margin-top:.25rem">ALARM INTELLIGENCE CONSOLE</div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.sidebar.markdown("### Explore alarm data")
date_min, date_max = data["Timestamp"].min().date(), data["Timestamp"].max().date()
date_selection = st.sidebar.date_input(
    "Time window",
    value=(date_min, date_max),
    min_value=date_min,
    max_value=date_max,
)
selected_severities = st.sidebar.multiselect(
    "Severity",
    options=SEVERITY_ORDER,
    default=SEVERITY_ORDER,
)
locations = sorted(data["Location"].dropna().unique().tolist())
selected_locations = st.sidebar.multiselect("Location", options=locations, default=locations)
alarm_types = sorted(data["Alarm_Type"].dropna().unique().tolist())
selected_alarm_types = st.sidebar.multiselect("Alarm type", options=alarm_types, default=alarm_types)
st.sidebar.markdown("---")
st.sidebar.caption(f"Dataset · {len(data):,} alarm events")
st.sidebar.caption(f"Model · {model.named_steps['classifier'].__class__.__name__}")

model_report = None
if paths["report"].exists():
    with open(paths["report"], "r", encoding="utf-8") as report_file:
        report_json = json.load(report_file)
        model_report = report_json["classification_report"]
    with st.sidebar.expander("Model validation snapshot"):
        validation_accuracy = model_report.get("accuracy", 0) * 100
        critical_recall = model_report.get("Critical", {}).get("recall", 0) * 100
        st.metric("Held-out accuracy", f"{validation_accuracy:.1f}%")
        st.metric("Critical alarm recall", f"{critical_recall:.1f}%")
        st.caption("Measured on a held-out split of synthetic data; real-world performance may differ.")

# ─────────────────────────────────────────────
# Filtering
# ─────────────────────────────────────────────
if isinstance(date_selection, (tuple, list)) and len(date_selection) == 2:
    start_date, end_date = date_selection
else:
    start_date = end_date = date_selection

filtered = data[
    data["Timestamp"].dt.date.between(start_date, end_date)
    & data["Severity"].isin(selected_severities)
    & data["Location"].isin(selected_locations)
    & data["Alarm_Type"].isin(selected_alarm_types)
].copy()
if filtered.empty:
    st.warning("No alarm events match these filters. Adjust the date range, severity, or location.")
    st.stop()

critical_count = int((filtered["Severity"] == "Critical").sum())
high_count = int((filtered["Severity"] == "High").sum())
medium_count = int((filtered["Severity"] == "Medium").sum())
low_count = int((filtered["Severity"] == "Low").sum())
critical_share = critical_count / len(filtered) * 100
avg_response = filtered["Response_Time_Minutes"].mean()
avg_duration = filtered["Duration_Minutes"].mean()

# ─────────────────────────────────────────────
# Hero Section
# ─────────────────────────────────────────────
st.markdown(
    f"""
    <section class="hero" aria-label="Alarm intelligence dashboard introduction">
      <div class="hero-copy">
        <div class="eyebrow">Operations · Predictive monitoring</div>
        <div class="hero-title">See the signal.<br><span>Skip the noise.</span></div>
        <div class="hero-sub">A clearer view of {len(filtered):,} alarm events. Find the patterns that deserve attention and let ML prioritize what matters.</div>
        <div class="hero-foot">
          <span class="hero-chip">🔴 {critical_count:,} critical events</span>
          <span class="hero-chip">📍 {len(selected_locations)} locations in view</span>
          <span class="hero-chip">🤖 ML-powered severity prediction</span>
        </div>
      </div>
      <div class="signal-field" role="img" aria-label="Animated severity signal bubbles">
        <div class="orb-halo"></div>
        <div class="signal-orb orb-critical" title="Critical alarms">CRITICAL</div>
        <div class="signal-orb orb-high" title="High severity alarms">HIGH</div>
        <div class="signal-orb orb-medium" title="Medium severity alarms">MEDIUM</div>
        <div class="signal-orb orb-low" title="Low severity alarms">LOW</div>
        <div class="signal-orb orb-small" title="Emerging signal"></div>
      </div>
    </section>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────
# Metric Cards
# ─────────────────────────────────────────────
metric_cols = st.columns(4)
metrics = [
    ("ALARM EVENTS", f"{len(filtered):,}", "Within the selected window", "📊", "mc-1"),
    ("CRITICAL EVENTS", f"{critical_count:,}", f"{critical_share:.1f}% of filtered alarms", "🔴", "mc-2"),
    ("AVG. RESPONSE", f"{avg_response:.1f} min", f"Average duration · {avg_duration:.1f} min", "⏱️", "mc-3"),
    ("HIGH + CRITICAL", f"{high_count + critical_count:,}", "Events to review first", "⚠️", "mc-4"),
]
for column, (label, value, hint, icon, mc_class) in zip(metric_cols, metrics):
    column.markdown(
        f'<div class="metric-card {mc_class}">'
        f'<div class="metric-icon">{icon}</div>'
        f'<div class="metric-label">{label}</div>'
        f'<div class="metric-value">{value}</div>'
        f'<div class="metric-hint">{hint}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

# ─────────────────────────────────────────────
# Tabs
# ─────────────────────────────────────────────
overview_tab, explore_tab, insights_tab, predict_tab, about_tab = st.tabs(
    ["✦  Overview", "◉  3D Explorer", "🧠  Model Insights", "✧  Predict", "ℹ️  About"]
)

# ═══════════════════════════════════════════
# TAB 1: Overview
# ═══════════════════════════════════════════
with overview_tab:
    st.markdown('<div class="section-kicker">Operational pulse</div>', unsafe_allow_html=True)
    trend_control, download_control = st.columns([1, 2])
    with trend_control:
        trend_grain = st.selectbox(
            "Trend interval",
            options=["Day", "Week", "Month"],
            index=1,
            key="trend_grain",
        )
    with download_control:
        csv_data = filtered.sort_values("Timestamp").to_csv(index=False).encode("utf-8")
        st.download_button(
            "↓  Download filtered alarm data",
            data=csv_data,
            file_name=f"alarm_events_{start_date}_{end_date}.csv",
            mime="text/csv",
            use_container_width=True,
            help="Exports the alarm rows that match the current sidebar filters.",
        )
    left, right = st.columns([1.45, 1])
    with left:
        resample_rule = {"Day": "D", "Week": "W", "Month": "MS"}[trend_grain]
        trend = (
            filtered.set_index("Timestamp")
            .resample(resample_rule)["Alarm_ID"]
            .count()
            .rename("Alarm events")
            .reset_index()
        )
        trend_fig = px.area(
            trend,
            x="Timestamp",
            y="Alarm events",
            template=PLOT_TEMPLATE,
            color_discrete_sequence=["#40d5c3"],
        )
        trend_fig.update_traces(line_width=2.5, fillcolor="rgba(64,213,195,.14)")
        trend_fig.update_layout(
            title=f"Alarm activity · {trend_grain.lower()}ly" if trend_grain != "Day" else "Alarm activity · daily",
            height=330,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            xaxis_title=None,
            yaxis_title="Events",
            hovermode="x unified",
        )
        st.plotly_chart(trend_fig, use_container_width=True)
    with right:
        severity = (
            filtered["Severity"].value_counts().reindex(SEVERITY_ORDER, fill_value=0)
            .rename_axis("Severity")
            .reset_index(name="Events")
        )
        severity_fig = px.pie(
            severity,
            names="Severity",
            values="Events",
            hole=0.72,
            color="Severity",
            color_discrete_map=COLORS,
            template=PLOT_TEMPLATE,
        )
        severity_fig.update_layout(
            title="Severity mix",
            height=330,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            showlegend=True,
            legend=dict(orientation="h", y=-.08, x=0),
        )
        severity_fig.update_traces(textposition="inside", textinfo="percent")
        st.plotly_chart(severity_fig, use_container_width=True)

    lower_left, lower_right = st.columns([1.15, 1])
    with lower_left:
        location_counts = (
            filtered.groupby("Location", as_index=False)
            .agg(Events=("Alarm_ID", "count"), Critical=("Severity", lambda values: (values == "Critical").sum()))
            .sort_values("Events", ascending=True)
        )
        location_fig = px.bar(
            location_counts,
            x="Events",
            y="Location",
            orientation="h",
            color="Critical",
            color_continuous_scale=["#41d6bd", "#ff5370"],
            template=PLOT_TEMPLATE,
            title="Alarm hotspots by location",
            hover_data={"Critical": True},
        )
        location_fig.update_layout(
            height=330,
            coloraxis_showscale=False,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            xaxis_title="Events",
            yaxis_title=None,
        )
        st.plotly_chart(location_fig, use_container_width=True)
    with lower_right:
        st.markdown('<div class="section-kicker">Latest alarm events</div>', unsafe_allow_html=True)
        latest = filtered.sort_values("Timestamp", ascending=False).head(8)
        st.dataframe(
            latest[["Timestamp", "Severity", "Alarm_Type", "Location", "Device_ID", "Status"]]
            .rename(columns={"Timestamp": "Time", "Alarm_Type": "Alarm type", "Device_ID": "Device"}),
            use_container_width=True,
            hide_index=True,
            height=290,
            column_config={
                "Time": st.column_config.DatetimeColumn(format="MMM D, HH:mm"),
                "Severity": st.column_config.TextColumn(),
            },
        )

    # ── Temporal Heatmap (NEW) ──
    st.markdown('<div class="section-kicker">⏰ Temporal alarm patterns</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note">Heatmap shows alarm density by hour of day and day of week — identify peak risk windows for staffing and response planning.</div>',
        unsafe_allow_html=True,
    )
    heat_data = filtered.copy()
    heat_data["Hour"] = heat_data["Timestamp"].dt.hour
    heat_data["DayName"] = heat_data["Timestamp"].dt.day_name()
    day_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    heat_pivot = heat_data.groupby(["DayName", "Hour"]).size().reset_index(name="Count")
    heat_pivot = heat_pivot.pivot(index="DayName", columns="Hour", values="Count").fillna(0)
    heat_pivot = heat_pivot.reindex(day_order)
    heat_fig = px.imshow(
        heat_pivot.values,
        labels=dict(x="Hour of Day", y="Day of Week", color="Alarm Count"),
        x=[str(h) for h in range(24)],
        y=day_order,
        color_continuous_scale=["#0a1422", "#1a4a5e", "#41d6bd", "#ffd166", "#ff5370"],
        template=PLOT_TEMPLATE,
        title="Alarm frequency · hour × day of week",
        aspect="auto",
    )
    heat_fig.update_layout(
        height=300,
        margin=dict(l=15, r=15, t=55, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(heat_fig, use_container_width=True)

    # ── Alarm Type Breakdown (NEW) ──
    st.markdown('<div class="section-kicker">🔧 Alarm type breakdown</div>', unsafe_allow_html=True)
    type_sev = filtered.groupby(["Alarm_Type", "Severity"]).size().reset_index(name="Count")
    type_sev["Severity"] = pd.Categorical(type_sev["Severity"], categories=SEVERITY_ORDER, ordered=True)
    type_fig = px.bar(
        type_sev,
        x="Alarm_Type",
        y="Count",
        color="Severity",
        color_discrete_map=COLORS,
        category_orders={"Severity": SEVERITY_ORDER},
        template=PLOT_TEMPLATE,
        title="Alarm types colored by severity",
        barmode="stack",
    )
    type_fig.update_layout(
        height=360,
        margin=dict(l=15, r=15, t=55, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis_title="Alarm Type",
        yaxis_title="Count",
        legend=dict(orientation="h", y=-.15, x=0),
    )
    st.plotly_chart(type_fig, use_container_width=True)

    with st.expander("Explore all matching alarm records"):
        st.caption(f"{len(filtered):,} events match the current filters.")
        st.dataframe(
            filtered.sort_values("Timestamp", ascending=False),
            use_container_width=True,
            hide_index=True,
            height=420,
        )

# ═══════════════════════════════════════════
# TAB 2: 3D Explorer
# ═══════════════════════════════════════════
with explore_tab:
    st.markdown('<div class="section-kicker">Move through the alarm landscape</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note">Rotate and zoom the scene. Use the timeline controls to animate alarms month by month; each point is an event.</div>',
        unsafe_allow_html=True,
    )
    max_points = max(100, min(1500, len(filtered)))
    volume = st.slider(
        "Point density",
        min_value=100,
        max_value=max_points,
        value=max(100, min(750, len(filtered))),
        step=50 if len(filtered) >= 150 else 1,
        help="Lower point counts keep the animated 3D view smooth on most devices.",
    )
    scene = filtered.copy()
    scene["Month"] = scene["Timestamp"].dt.to_period("M").astype(str)
    frame_order = sorted(scene["Month"].unique().tolist())
    scene["Month"] = pd.Categorical(scene["Month"], categories=frame_order, ordered=True)
    if len(scene) > volume:
        scene = scene.sample(n=volume, random_state=17)
    scene["Severity"] = pd.Categorical(scene["Severity"], categories=SEVERITY_ORDER, ordered=True)
    scene = scene.sort_values("Month")
    scene_fig = px.scatter_3d(
        scene,
        x="Duration_Minutes",
        y="Response_Time_Minutes",
        z="Frequency",
        color="Severity",
        animation_frame="Month",
        animation_group="Alarm_ID",
        hover_name="Alarm_ID",
        hover_data=["Alarm_Type", "Location", "Device_ID", "Status", "Timestamp"],
        color_discrete_map=COLORS,
        category_orders={"Severity": SEVERITY_ORDER, "Month": frame_order},
        template=PLOT_TEMPLATE,
        opacity=0.82,
        title="Alarm events · duration × response × frequency",
        labels={
            "Duration_Minutes": "Duration (min)",
            "Response_Time_Minutes": "Response (min)",
            "Frequency": "Frequency",
        },
    )
    scene_fig.update_layout(
        height=650,
        margin=dict(l=0, r=0, t=55, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        scene=dict(
            bgcolor="rgba(0,0,0,0)",
            xaxis=dict(backgroundcolor="rgba(0,0,0,0)", gridcolor="rgba(143,161,188,.16)"),
            yaxis=dict(backgroundcolor="rgba(0,0,0,0)", gridcolor="rgba(143,161,188,.16)"),
            zaxis=dict(backgroundcolor="rgba(0,0,0,0)", gridcolor="rgba(143,161,188,.16)"),
            camera=dict(eye=dict(x=1.45, y=1.45, z=1.1)),
        ),
        sliders=[dict(active=0, x=0.18, y=0.02, len=0.78, currentvalue=dict(prefix="Month · "))],
    )
    scene_fig.update_traces(marker=dict(size=4))
    scene_fig.update_layout(
        updatemenus=[
            dict(
                type="buttons",
                showactive=False,
                x=0.02,
                y=0.02,
                xanchor="left",
                yanchor="bottom",
                buttons=[
                    dict(
                        label="▶ Play",
                        method="animate",
                        args=[None, {"frame": {"duration": 650, "redraw": True}, "fromcurrent": True}],
                    ),
                    dict(
                        label="❚❚ Pause",
                        method="animate",
                        args=[[None], {"frame": {"duration": 0, "redraw": False}, "mode": "immediate"}],
                    ),
                ],
            )
        ]
    )
    st.plotly_chart(scene_fig, use_container_width=True, config={"displaylogo": False})
    st.caption("The chart is an interactive visualization of the selected historical alarm records, not a real-time feed.")

# ═══════════════════════════════════════════
# TAB 3: Model Insights (NEW)
# ═══════════════════════════════════════════
with insights_tab:
    st.markdown('<div class="section-title">🧠 Model Intelligence Report</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note">Understand how the Random Forest model makes severity predictions — which features drive decisions, how well it classifies each severity level, and where it makes mistakes.</div>',
        unsafe_allow_html=True,
    )

    # ── Key model metrics ──
    if model_report:
        acc = model_report.get("accuracy", 0) * 100
        macro_f1 = model_report.get("macro avg", {}).get("f1-score", 0) * 100
        weighted_f1 = model_report.get("weighted avg", {}).get("f1-score", 0) * 100
        crit_recall = model_report.get("Critical", {}).get("recall", 0) * 100

        mcols = st.columns(4)
        model_metrics = [
            ("ACCURACY", f"{acc:.1f}%", "Overall correct predictions", "🎯", "mc-1"),
            ("MACRO F1", f"{macro_f1:.1f}%", "Unweighted avg across classes", "📐", "mc-2"),
            ("WEIGHTED F1", f"{weighted_f1:.1f}%", "Sample-weighted avg F1", "⚖️", "mc-3"),
            ("CRITICAL RECALL", f"{crit_recall:.1f}%", "% of critical alarms caught", "🔴", "mc-4"),
        ]
        for col, (label, value, hint, icon, mc) in zip(mcols, model_metrics):
            col.markdown(
                f'<div class="metric-card {mc}">'
                f'<div class="metric-icon">{icon}</div>'
                f'<div class="metric-label">{label}</div>'
                f'<div class="metric-value">{value}</div>'
                f'<div class="metric-hint">{hint}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    fi_col, cm_col = st.columns([1, 1])

    # ── Feature Importance ──
    with fi_col:
        st.markdown('<div class="section-kicker">🏗️ Feature importance</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="note">Which alarm attributes most influence severity predictions. Higher importance = more decision weight.</div>',
            unsafe_allow_html=True,
        )
        importance_df = get_feature_importance(model)
        importance_df["Percentage"] = (importance_df["Importance"] / importance_df["Importance"].sum() * 100).round(1)

        fi_fig = px.bar(
            importance_df,
            x="Percentage",
            y="Feature",
            orientation="h",
            template=PLOT_TEMPLATE,
            title="Feature importance (% contribution)",
            text=importance_df["Percentage"].map(lambda v: f"{v:.1f}%"),
            color="Percentage",
            color_continuous_scale=["#1a4a5e", "#41d6bd", "#6fe0d0"],
        )
        fi_fig.update_layout(
            height=420,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            coloraxis_showscale=False,
            yaxis=dict(autorange="reversed"),
            xaxis_title="Importance (%)",
            yaxis_title=None,
        )
        fi_fig.update_traces(textposition="outside")
        st.plotly_chart(fi_fig, use_container_width=True)

    # ── Confusion Matrix ──
    with cm_col:
        st.markdown('<div class="section-kicker">📊 Confusion matrix</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="note">How well the model classifies each severity. Diagonal = correct predictions. Off-diagonal = misclassifications.</div>',
            unsafe_allow_html=True,
        )
        if paths["report"].exists():
            with open(paths["report"], "r", encoding="utf-8") as f:
                full_report = json.load(f)
            cm = full_report.get("confusion_matrix", [])
            labels = full_report.get("classes", ["Low", "Medium", "High", "Critical"])
            if cm:
                cm_array = np.array(cm)
                cm_fig = px.imshow(
                    cm_array,
                    labels=dict(x="Predicted Severity", y="Actual Severity", color="Count"),
                    x=labels,
                    y=labels,
                    color_continuous_scale=["#0a1422", "#1a4a5e", "#41d6bd", "#ffd166", "#ff5370"],
                    template=PLOT_TEMPLATE,
                    title="Classification confusion matrix",
                    text_auto=True,
                    aspect="auto",
                )
                cm_fig.update_layout(
                    height=420,
                    margin=dict(l=15, r=15, t=55, b=10),
                    paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(cm_fig, use_container_width=True)

    # ── Per-class performance ──
    st.markdown('<div class="section-kicker">📈 Per-class performance breakdown</div>', unsafe_allow_html=True)
    if model_report:
        perf_data = []
        for sev in ["Low", "Medium", "High", "Critical"]:
            if sev in model_report:
                perf_data.append({
                    "Severity": sev,
                    "Precision": round(model_report[sev]["precision"] * 100, 1),
                    "Recall": round(model_report[sev]["recall"] * 100, 1),
                    "F1-Score": round(model_report[sev]["f1-score"] * 100, 1),
                    "Support": int(model_report[sev]["support"]),
                })
        perf_df = pd.DataFrame(perf_data)

        perf_fig = go.Figure()
        for metric, color in [("Precision", "#41d6bd"), ("Recall", "#ffad5c"), ("F1-Score", "#ff5370")]:
            perf_fig.add_trace(go.Bar(
                name=metric,
                x=perf_df["Severity"],
                y=perf_df[metric],
                marker_color=color,
                text=perf_df[metric].map(lambda v: f"{v:.1f}%"),
                textposition="outside",
            ))
        perf_fig.update_layout(
            barmode="group",
            template=PLOT_TEMPLATE,
            title="Precision · Recall · F1 by severity class",
            height=370,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            yaxis_title="Percentage (%)",
            xaxis_title=None,
            legend=dict(orientation="h", y=-.12, x=0),
        )
        st.plotly_chart(perf_fig, use_container_width=True)

    # ── Alarm Intelligence Score Distribution (NEW) ──
    st.markdown('<div class="section-kicker">🧮 Alarm intelligence score distribution</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note">The Alarm Intelligence Score combines severity weight, alarm history, duration, response time, and frequency into a 0–100 risk score. Higher scores = more urgent alarms.</div>',
        unsafe_allow_html=True,
    )
    engineered = engineer_features(filtered)
    score_col_l, score_col_r = st.columns([1.5, 1])
    with score_col_l:
        score_fig = px.histogram(
            engineered,
            x="Alarm_Intelligence_Score",
            color="Severity",
            color_discrete_map=COLORS,
            category_orders={"Severity": SEVERITY_ORDER},
            template=PLOT_TEMPLATE,
            title="Alarm Intelligence Score distribution by severity",
            nbins=30,
            barmode="overlay",
            opacity=0.75,
        )
        score_fig.update_layout(
            height=360,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            xaxis_title="Alarm Intelligence Score",
            yaxis_title="Count",
            legend=dict(orientation="h", y=-.12, x=0),
        )
        st.plotly_chart(score_fig, use_container_width=True)
    with score_col_r:
        avg_scores = engineered.groupby("Severity")["Alarm_Intelligence_Score"].mean().reindex(SEVERITY_ORDER)
        gauge_fig = go.Figure()
        for sev in SEVERITY_ORDER:
            val = avg_scores.get(sev, 0)
            gauge_fig.add_trace(go.Bar(
                name=sev,
                x=[sev],
                y=[val],
                marker_color=COLORS[sev],
                text=[f"{val:.1f}"],
                textposition="outside",
            ))
        gauge_fig.update_layout(
            template=PLOT_TEMPLATE,
            title="Average Intelligence Score by severity",
            height=360,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            showlegend=False,
            yaxis_title="Avg Score",
            xaxis_title=None,
        )
        st.plotly_chart(gauge_fig, use_container_width=True)

    # ── Correlation Matrix (NEW) ──
    st.markdown('<div class="section-kicker">🔗 Feature correlation matrix</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note">Pearson correlations between numeric alarm features. Strong correlations reveal redundant features or confirm expected relationships.</div>',
        unsafe_allow_html=True,
    )
    numeric_cols = ["Duration_Minutes", "Response_Time_Minutes", "Frequency", "Previous_Alarm_Count", "Hour", "Day_Of_Week", "Weekend", "Repeated_Alarm_Flag"]
    avail_cols = [c for c in numeric_cols if c in engineered.columns]
    if avail_cols:
        corr_matrix = engineered[avail_cols].corr()
        corr_fig = px.imshow(
            corr_matrix.values,
            labels=dict(color="Correlation"),
            x=avail_cols,
            y=avail_cols,
            color_continuous_scale=["#ff5370", "#0a1422", "#41d6bd"],
            color_continuous_midpoint=0,
            template=PLOT_TEMPLATE,
            title="Feature correlation heatmap",
            text_auto=".2f",
            aspect="auto",
        )
        corr_fig.update_layout(
            height=420,
            margin=dict(l=15, r=15, t=55, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(corr_fig, use_container_width=True)

# ═══════════════════════════════════════════
# TAB 4: Predict
# ═══════════════════════════════════════════
with predict_tab:
    st.markdown('<div class="section-kicker">Decision support · single alarm prediction</div>', unsafe_allow_html=True)
    st.markdown("Describe an alarm event to estimate its severity and see the model's confidence.")
    with st.form("alarm_prediction_form"):
        input_left, input_right = st.columns(2)
        with input_left:
            alarm_type = st.selectbox(
                "Alarm type",
                sorted(data["Alarm_Type"].dropna().unique()),
                key="prediction_alarm_type",
            )
            location = st.selectbox(
                "Location",
                sorted(data["Location"].dropna().unique()),
                key="prediction_location",
            )
            device_id = st.selectbox(
                "Device",
                sorted(data["Device_ID"].dropna().unique()),
                key="prediction_device",
            )
            status = st.selectbox("Current status", ["Open", "Acknowledged", "Closed"])
        with input_right:
            duration = st.slider("Alarm duration · minutes", 5, 300, 60)
            response_time = st.slider("Response time · minutes", 1, 180, 20)
            frequency = st.slider("Occurrences in the selected period", 1, 20, 3)
            previous_alarm_count = st.slider("Previous alarms from this device", 0, 10, 1)
        timestamp = st.date_input("Alarm date", value=end_date, key="prediction_date")
        submitted = st.form_submit_button("✦  Analyze alarm", use_container_width=True)

    if submitted:
        row = {
            "Alarm_ID": "USER_INPUT",
            "Timestamp": str(timestamp),
            "Alarm_Type": alarm_type,
            "Location": location,
            "Device_ID": device_id,
            "Severity": "Low",
            "Status": status,
            "Duration_Minutes": duration,
            "Response_Time_Minutes": response_time,
            "Frequency": frequency,
            "Previous_Alarm_Count": previous_alarm_count,
            "Root_Cause": "Unknown",
            "Department": "Operations",
        }
        with st.spinner("Evaluating alarm characteristics…"):
            st.session_state["alarm_prediction"] = predict_alarm_severity(model, row)

    result = st.session_state.get("alarm_prediction")
    if result:
        st.markdown('<div class="divider"></div>', unsafe_allow_html=True)
        result_left, result_right = st.columns([.8, 1.2])
        predicted = result["prediction"]
        with result_left:
            st.markdown('<div class="section-kicker">Model assessment</div>', unsafe_allow_html=True)
            st.markdown(
                f'<div class="metric-card mc-1">'
                f'<div class="metric-label">PREDICTED SEVERITY</div>'
                f'<div class="metric-value" style="color:{COLORS.get(predicted, "#edf3ff")}">{predicted.upper()}</div>'
                f'<div class="metric-hint">Use as decision support; verify against operating procedures.</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
            if predicted == "Critical":
                st.error("🚨 Critical-risk prediction: prioritize immediate human review.")
            elif predicted == "High":
                st.warning("⚠️ Elevated-risk prediction: review promptly.")
            else:
                st.info("ℹ️ Continue monitoring and follow standard response procedures.")
        with result_right:
            probabilities = pd.DataFrame(
                {"Severity": list(result["probabilities"]), "Probability": list(result["probabilities"].values())}
            )
            probability_fig = px.bar(
                probabilities,
                x="Probability",
                y="Severity",
                orientation="h",
                color="Severity",
                color_discrete_map=COLORS,
                category_orders={"Severity": SEVERITY_ORDER},
                template=PLOT_TEMPLATE,
                title="Model confidence by severity",
                text=probabilities["Probability"].map(lambda value: f"{value:.1f}%"),
            )
            probability_fig.update_layout(
                height=270,
                margin=dict(l=10, r=15, t=55, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                showlegend=False,
                xaxis_title="Probability (%)",
                yaxis_title=None,
            )
            probability_fig.update_traces(textposition="outside")
            st.plotly_chart(probability_fig, use_container_width=True)
        st.caption("This model was trained on synthetic project data. Treat predictions as a demonstration until validated on representative operational data.")

# ═══════════════════════════════════════════
# TAB 5: About (NEW)
# ═══════════════════════════════════════════
with about_tab:
    st.markdown('<div class="section-title">About This Project</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note" style="margin-bottom:1.2rem">Enhancing Alarm Intelligence Through Machine Learning — a comprehensive end-to-end ML pipeline for industrial alarm management.</div>',
        unsafe_allow_html=True,
    )

    # Project overview
    st.markdown(
        """
        <div class="glass-panel">
          <h3 style="margin-top:0;color:#6fe0d0">🎯 Project Goal</h3>
          <p style="color:#9aacc4;line-height:1.7;font-size:.92rem">
            Industrial environments generate thousands of alarms daily, overwhelming operators and causing
            <strong style="color:#ff5370">alarm fatigue</strong> — a condition where critical alarms are missed
            because operators become desensitized to the sheer volume of alerts. This project applies
            <strong style="color:#6fe0d0">Machine Learning</strong> to automatically classify alarm severity,
            prioritize critical events, and provide actionable intelligence for operational decision-making.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Pipeline steps
    st.markdown('<div class="section-kicker" style="margin-top:1.5rem">🔄 ML pipeline workflow</div>', unsafe_allow_html=True)
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown(
            """
            <div class="info-card">
              <div class="icon">📊</div>
              <h4>1. Data Generation & Cleaning</h4>
              <p>5,000 synthetic alarm records with realistic distributions — alarm types, locations, devices, timestamps,
              durations, and response times. Data cleaning handles missing values, duplicates, and type normalization.</p>
            </div>
            <div class="info-card" style="animation-delay:.15s">
              <div class="icon">🔍</div>
              <h4>2. Exploratory Data Analysis</h4>
              <p>Severity distributions, hourly alarm patterns, location hotspot analysis, and temporal trends
              to understand the operational landscape before modeling.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col2:
        st.markdown(
            """
            <div class="info-card">
              <div class="icon">⚙️</div>
              <h4>3. Feature Engineering</h4>
              <p>Time-based features (hour, day-of-week, weekend), alarm history (repeated alarm flag, previous count),
              device risk rates, location risk rates, and a composite Alarm Intelligence Score (0–100).</p>
            </div>
            <div class="info-card" style="animation-delay:.15s">
              <div class="icon">🤖</div>
              <h4>4. Model Training</h4>
              <p>Random Forest Classifier with 300 estimators, balanced class weighting, and a preprocessing pipeline
              that handles both numeric imputation and one-hot encoding of categorical features.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col3:
        st.markdown(
            """
            <div class="info-card">
              <div class="icon">📈</div>
              <h4>5. Model Evaluation</h4>
              <p>Classification reports, confusion matrices, per-class precision/recall/F1, and feature importance
              analysis to validate the model's decision-making quality.</p>
            </div>
            <div class="info-card" style="animation-delay:.15s">
              <div class="icon">🚀</div>
              <h4>6. Interactive Deployment</h4>
              <p>This Streamlit dashboard provides real-time filtering, 3D alarm exploration, single-alarm severity
              prediction, and comprehensive model performance visualization.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Key features
    st.markdown('<div class="section-kicker" style="margin-top:1rem">✨ Key features</div>', unsafe_allow_html=True)
    features_html = """
    <div class="glass-panel" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:1rem;">
      <div>
        <span class="stat-badge">🔮 Severity Prediction</span>
        <p style="color:#9aacc4;font-size:.84rem;margin-top:.5rem">Multi-class classification of alarm severity (Low, Medium, High, Critical) using Random Forest.</p>
      </div>
      <div>
        <span class="stat-badge">📊 3D Visualization</span>
        <p style="color:#9aacc4;font-size:.84rem;margin-top:.5rem">Interactive, animated 3D scatter plot exploring alarm duration × response × frequency across time.</p>
      </div>
      <div>
        <span class="stat-badge">🧮 Intelligence Scoring</span>
        <p style="color:#9aacc4;font-size:.84rem;margin-top:.5rem">Composite 0–100 Alarm Intelligence Score combining severity, history, duration, and response metrics.</p>
      </div>
      <div>
        <span class="stat-badge">⏰ Temporal Heatmaps</span>
        <p style="color:#9aacc4;font-size:.84rem;margin-top:.5rem">Hour × Day-of-Week heatmaps for identifying peak risk windows and staffing needs.</p>
      </div>
      <div>
        <span class="stat-badge">🏗️ Feature Analysis</span>
        <p style="color:#9aacc4;font-size:.84rem;margin-top:.5rem">Feature importance and correlation analysis to understand what drives severity predictions.</p>
      </div>
      <div>
        <span class="stat-badge">📥 Data Export</span>
        <p style="color:#9aacc4;font-size:.84rem;margin-top:.5rem">Download filtered alarm data as CSV for external analysis and reporting.</p>
      </div>
    </div>
    """
    st.markdown(features_html, unsafe_allow_html=True)

    # Tech stack
    st.markdown('<div class="section-kicker" style="margin-top:1.5rem">🛠️ Technology stack</div>', unsafe_allow_html=True)
    st.markdown(
        """
        <div class="glass-panel">
          <div style="display:flex;flex-wrap:wrap;gap:.5rem;">
            <span class="hero-chip" style="animation:none">🐍 Python</span>
            <span class="hero-chip" style="animation:none">📊 Pandas</span>
            <span class="hero-chip" style="animation:none">🔢 NumPy</span>
            <span class="hero-chip" style="animation:none">🤖 Scikit-learn</span>
            <span class="hero-chip" style="animation:none">📈 Plotly</span>
            <span class="hero-chip" style="animation:none">🎨 Streamlit</span>
            <span class="hero-chip" style="animation:none">📉 Matplotlib</span>
            <span class="hero-chip" style="animation:none">🎭 Seaborn</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Dataset schema
    st.markdown('<div class="section-kicker" style="margin-top:1rem">📋 Dataset schema</div>', unsafe_allow_html=True)
    schema_data = pd.DataFrame({
        "Feature": [
            "Alarm_ID", "Timestamp", "Alarm_Type", "Location", "Device_ID",
            "Severity", "Status", "Duration_Minutes", "Response_Time_Minutes",
            "Frequency", "Previous_Alarm_Count", "Root_Cause", "Department",
        ],
        "Type": [
            "ID", "Datetime", "Categorical", "Categorical", "Categorical",
            "Target", "Categorical", "Numeric", "Numeric",
            "Numeric", "Numeric", "Categorical", "Categorical",
        ],
        "Description": [
            "Unique alarm identifier (ALM-00001)",
            "Alarm occurrence timestamp",
            "Type of alarm (e.g., Power_Failure, Temperature_High)",
            "Facility location (e.g., Plant_A, Boiler_Hall)",
            "Device identifier (D001–D050)",
            "Severity label — the prediction target",
            "Current alarm status (Open, Acknowledged, Closed)",
            "How long the alarm has been active (minutes)",
            "Time taken to respond to the alarm (minutes)",
            "Number of times this alarm occurred in the period",
            "Prior alarm count from the same device",
            "Root cause category (Electrical, Thermal, etc.)",
            "Responsible department (Operations, Maintenance, etc.)",
        ],
    })
    st.dataframe(schema_data, use_container_width=True, hide_index=True, height=500)

    st.markdown(
        """
        <div class="glass-panel" style="margin-top:1rem;text-align:center">
          <p style="color:#71849f;font-size:.82rem;margin:0">
            Built as an academic project · <strong style="color:var(--accent)">Drishya AI Labs</strong> · Enhancing Alarm Intelligence Through Machine Learning
            <br>All data is synthetic; predictions should be validated against real operational data before deployment.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
