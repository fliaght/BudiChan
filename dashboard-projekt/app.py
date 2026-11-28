import time
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_folium import st_folium

from db import DEVICE_LOCATIONS, get_conn, init_db

BERLIN_TZ = ZoneInfo("Europe/Berlin")

st.set_page_config(
    page_title="Kaiserslautern Sensor Telemetry",
    page_icon="📡",
    layout="wide",
)
init_db()


def format_berlin_time(series: pd.Series) -> pd.Series:
    dt = pd.to_datetime(series, errors="coerce", utc=True)
    return dt.dt.tz_convert(BERLIN_TZ)


def get_demo_dataframe() -> pd.DataFrame:
    base = datetime.now(BERLIN_TZ).replace(minute=0, second=0, microsecond=0)
    rows = []
    for i in range(6):
        ts = (base - timedelta(minutes=(5 - i) * 15)).isoformat()
        rows.append(
            {
                "timestamp": ts,
                "device_id": "track2:4",
                "count": 12 + i * 3,
                "temperature": round(5.2 + i * 0.2, 1),
                "humidity": 76.0 - i,
                "noise": round(54.0 + i * 1.1, 1),
                "pm2_5": round(7.5 + i * 0.3, 1),
                "speed": round(28.0 + i * 1.5, 1),
                "is_simulated": 1,
            }
        )
    return pd.DataFrame(rows)


def load_live_dataframe() -> pd.DataFrame:
    with get_conn() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            )
        }
        if "api_readings" not in tables:
            return pd.DataFrame()

        raw_df = pd.read_sql_query(
            """
            SELECT device_id, metric, ts, value
            FROM api_readings
            WHERE value IS NOT NULL
            ORDER BY id DESC
            LIMIT 5000
            """,
            conn,
        )

    if raw_df.empty:
        return pd.DataFrame()

    pivoted = (
        raw_df.pivot_table(
            index=["ts", "device_id"],
            columns="metric",
            values="value",
            aggfunc="last",
        )
        .reset_index()
        .rename(columns={"ts": "timestamp"})
    )

    for col in ["count", "temperature", "humidity", "noise", "pm2_5", "pm10", "speed"]:
        if col not in pivoted.columns:
            pivoted[col] = None

    pivoted["is_simulated"] = 0
    return pivoted.sort_values("timestamp").reset_index(drop=True)


st.sidebar.title("Controls")
safe_mode = st.sidebar.toggle(
    "Demo Safe-Mode (Simulated Fallback)",
    value=False,
    help="Use deterministic sample data if network or live sensors are unavailable during your pitch.",
)
auto_refresh = st.sidebar.checkbox(
    "Auto-refresh (every 30s)",
    value=not safe_mode,
)

st.title("📡 Kaiserslautern Sensor Telemetry (API v1)")
st.caption("Live ingestion from /api/v1/readings into local SQLite · Times shown in Europe/Berlin")

if safe_mode:
    st.warning("Demo Safe-Mode active: showing simulated sample readings.")
    df = get_demo_dataframe()
else:
    df = load_live_dataframe()

if df.empty:
    st.info(
        "No live rows in `api_readings` yet. Make sure `api_ingest.py` is running, "
        "or enable **Demo Safe-Mode** in the sidebar."
    )
    if auto_refresh and not safe_mode:
        time.sleep(30)
        st.rerun()
    st.stop()

df["dt_local"] = format_berlin_time(df["timestamp"])
df = df.dropna(subset=["dt_local"]).sort_values("dt_local").reset_index(drop=True)

available_devices = sorted(df["device_id"].astype(str).unique().tolist())
selected_devices = st.sidebar.multiselect(
    "Devices",
    options=available_devices,
    default=available_devices,
)

if not selected_devices:
    st.info("Select at least one device in the sidebar.")
    st.stop()

filtered = df[df["device_id"].astype(str).isin(selected_devices)].copy()
latest_dt = filtered["dt_local"].max()
latest_rows = filtered[filtered["dt_local"] == latest_dt]

st.markdown(f"**Latest reading time:** `{latest_dt.strftime('%Y-%m-%d %H:%M:%S %Z')}`")

k1, k2, k3, k4 = st.columns(4)
count_sum = latest_rows["count"].dropna().sum() if latest_rows["count"].notna().any() else None
temp_avg = latest_rows["temperature"].dropna().mean() if latest_rows["temperature"].notna().any() else None
noise_avg = latest_rows["noise"].dropna().mean() if latest_rows["noise"].notna().any() else None
pm25_avg = latest_rows["pm2_5"].dropna().mean() if latest_rows["pm2_5"].notna().any() else None

k1.metric("Count (latest)", f"{count_sum:.0f}" if count_sum is not None else "–")
k2.metric("Temperature (°C)", f"{temp_avg:.1f} °C" if temp_avg is not None else "–")
k3.metric("Noise (dB)", f"{noise_avg:.1f} dB" if noise_avg is not None else "–")
k4.metric("PM2.5 (µg/m³)", f"{pm25_avg:.1f}" if pm25_avg is not None else "–")

numeric_metrics = [
    m
    for m in ["count", "temperature", "humidity", "noise", "pm2_5", "pm10", "speed"]
    if m in filtered.columns and filtered[m].notna().any()
]
chosen_metric = st.selectbox("Chart metric", options=numeric_metrics or ["count"])

col_chart, col_map = st.columns([1.2, 1])

with col_chart:
    st.subheader(f"Time Series: `{chosen_metric}`")
    fig = px.line(
        filtered,
        x="dt_local",
        y=chosen_metric,
        color="device_id",
        markers=True,
        labels={"dt_local": "Time (Europe/Berlin)"},
    )
    st.plotly_chart(fig, use_container_width=True)

with col_map:
    st.subheader("Device Locations")
    map_points = []
    for dev_id in selected_devices:
        loc = DEVICE_LOCATIONS.get(str(dev_id))
        if loc:
            dev_latest = latest_rows[latest_rows["device_id"].astype(str) == str(dev_id)]
            val_txt = (
                f"{dev_latest[chosen_metric].iloc[-1]}"
                if not dev_latest.empty and pd.notna(dev_latest[chosen_metric].iloc[-1])
                else "–"
            )
            map_points.append(
                {
                    "dev_id": str(dev_id),
                    "name": loc["name"],
                    "lat": loc["lat"],
                    "lon": loc["lon"],
                    "val_txt": val_txt,
                }
            )

    if map_points:
        avg_lat = sum(p["lat"] for p in map_points) / len(map_points)
        avg_lon = sum(p["lon"] for p in map_points) / len(map_points)
        m = folium.Map(location=[avg_lat, avg_lon], zoom_start=13, tiles="OpenStreetMap")
        for p in map_points:
            folium.CircleMarker(
                location=[p["lat"], p["lon"]],
                radius=14,
                color="#1d4ed8",
                fill=True,
                fill_opacity=0.8,
                popup=f"<b>{p['name']}</b><br>ID: {p['dev_id']}<br>{chosen_metric}: {p['val_txt']}",
                tooltip=f"{p['name']} ({chosen_metric}: {p['val_txt']})",
            ).add_to(m)
        st_folium(m, width=None, height=380, returned_objects=[])
    else:
        st.info("No map coordinates configured for the selected device IDs.")

with st.expander("Recent Pivoted Readings"):
    show_cols = ["dt_local", "device_id"] + numeric_metrics
    st.dataframe(
        filtered[show_cols].sort_values("dt_local", ascending=False),
        use_container_width=True,
        hide_index=True,
    )

if auto_refresh and not safe_mode:
    time.sleep(30)
    st.rerun()
