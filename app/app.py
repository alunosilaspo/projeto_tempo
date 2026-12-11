import base64
import html
import os
import re
import sqlite3
import subprocess
import sys
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="Dashboard de Clima - Juiz de Fora",
    page_icon="🌦️",
    layout="wide",
)

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "imagens", "logo.png")
DB_PATH = os.path.join(BASE_DIR, "dados", "weather.db")
COLETOR_PATH = os.path.join(APP_DIR, "coletor.py")
LOCAL_ICONS_DIR = os.path.join(
    BASE_DIR, "icones", "PNG", "1st Set - Color"
)

ICON_BASE_URL = (
    "https://raw.githubusercontent.com/visualcrossing/WeatherIcons/main/PNG/"
    "1st%20Set%20-%20Color/"
)

# Biblioteca central de ícones disponíveis na pasta local (com fallback no GitHub)
ICON_LIBRARY = {
    "clear-day": "clear-day.png",
    "clear-night": "clear-night.png",
    "cloudy": "cloudy.png",
    "fog": "fog.png",
    "hail": "hail.png",
    "partly-cloudy-day": "partly-cloudy-day.png",
    "partly-cloudy-night": "partly-cloudy-night.png",
    "rain": "rain.png",
    "rain-snow": "rain-snow.png",
    "rain-snow-showers-day": "rain-snow-showers-day.png",
    "rain-snow-showers-night": "rain-snow-showers-night.png",
    "showers-day": "showers-day.png",
    "showers-night": "showers-night.png",
    "sleet": "sleet.png",
    "snow": "snow.png",
    "snow-showers-day": "snow-showers-day.png",
    "snow-showers-night": "snow-showers-night.png",
    "thunder": "thunder.png",
    "thunder-rain": "thunder-rain.png",
    "thunder-showers-day": "thunder-showers-day.png",
    "thunder-showers-night": "thunder-showers-night.png",
    "wind": "wind.png",
}

# Mapeamento manual de combinações (ordem não importa; ajuste o .png conforme preferir)
CONDITION_COMBINATION_ICONS = {
    # Chuva + Nublado / Nuvens
    frozenset({"chuva", "nublado"}): "rain.png",
    frozenset({"chuva", "nuvens"}): "showers-day.png",
    frozenset({"chuvoso", "nublado"}): "rain.png",
    frozenset({"rain", "overcast"}): "rain.png",
    frozenset({"rain", "cloudy"}): "showers-day.png",
    # Parcialmente nublado + Chuva
    frozenset({"chuva", "parcialmente"}): "showers-day.png",
    frozenset({"rain", "partially"}): "showers-day.png",
    # Tempestade + Chuva / Nuvens
    frozenset({"tempestade", "chuva"}): "thunder-rain.png",
    frozenset({"tempestade", "nublado"}): "thunder-rain.png",
    frozenset({"thunderstorm", "rain"}): "thunder-rain.png",
    # Chuva + Neve
    frozenset({"chuva", "neve"}): "rain-snow.png",
    frozenset({"rain", "snow"}): "rain-snow.png",
}

COORD_CITY_MAP = {
    "-21.7654,-43.3487": "Juiz de Fora, MG, Brasil",
    "-16.1787,-40.6945": "Almenara, MG, Brasil",
}


def is_coord_string(val: str | None) -> bool:
    if not val:
        return False
    s = str(val).strip()
    return bool(re.fullmatch(r"-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?", s))


def format_location_label(r_loc: pd.Series) -> str:
    loc_id = int(r_loc["id"]) if "id" in r_loc and pd.notna(r_loc["id"]) else 0
    resolved = str(r_loc.get("resolved_address") or "").strip()
    addr = str(r_loc.get("address") or "").strip()

    for cand in (resolved, addr):
        norm = re.sub(r"\s+", "", cand)
        if norm in COORD_CITY_MAP:
            return COORD_CITY_MAP[norm]

    if resolved and not is_coord_string(resolved):
        return resolved
    if addr and not is_coord_string(addr):
        return addr
    return resolved or addr or f"Local {loc_id}"


def get_logo_base64(path: str) -> str | None:
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


@st.cache_data(show_spinner=False)
def get_local_icon_data_uri(filename: str) -> str | None:
    if not filename:
        return None
    full_path = os.path.join(LOCAL_ICONS_DIR, filename)
    if not os.path.isfile(full_path):
        return None
    try:
        with open(full_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        return f"data:image/png;base64,{b64}"
    except OSError:
        return None


def resolve_icon_filename(
    icon_name=None,
    conditions=None,
    is_night: bool = False,
) -> str:
    period_suffix = "night" if is_night else "day"
    tokens = set()

    if pd.notna(conditions) and str(conditions).strip():
        raw_parts = [
            p.strip().lower() for p in str(conditions).split(",") if p.strip()
        ]
        for part in raw_parts:
            for word in re.split(r"[\s/]+", part):
                if word:
                    tokens.add(word)

        # 1) Avalia combinações manuais primeiro (ordem das palavras não importa)
        for combo_keys, mapped_file in CONDITION_COMBINATION_ICONS.items():
            if combo_keys.issubset(tokens):
                if mapped_file.endswith("-day.png") and is_night:
                    cand_night = mapped_file.replace("-day.png", "-night.png")
                    if os.path.isfile(os.path.join(LOCAL_ICONS_DIR, cand_night)):
                        return cand_night
                return mapped_file

        # 2) Condição simples quando não há combinação explícita
        if any(t in tokens for t in ("tempestade", "thunderstorm", "trovão")):
            if any(t in tokens for t in ("chuva", "rain", "pancadas", "showers")):
                return f"thunder-showers-{period_suffix}.png"
            return "thunder.png"
        if any(t in tokens for t in ("granizo", "hail")):
            return "hail.png"
        if any(t in tokens for t in ("neve", "snow")):
            return f"snow-showers-{period_suffix}.png"
        if any(t in tokens for t in ("chuva", "rain", "chuvoso", "pancadas", "showers")):
            if any(t in tokens for t in ("parcialmente", "partially", "nuvens", "nublado")):
                return f"showers-{period_suffix}.png"
            return "rain.png"
        if any(t in tokens for t in ("neblina", "névoa", "fog")):
            return "fog.png"
        if any(t in tokens for t in ("vento", "wind", "ventania")):
            return "wind.png"
        if any(t in tokens for t in ("parcialmente", "partially")):
            return f"partly-cloudy-{period_suffix}.png"
        if any(t in tokens for t in ("nublado", "overcast", "cloudy", "nuvens")):
            return "cloudy.png"
        if any(t in tokens for t in ("limpo", "clear", "ensolarado", "sol")):
            return f"clear-{period_suffix}.png"

    # 3) Fallback para o campo icon retornado pela API
    if pd.notna(icon_name) and str(icon_name).strip():
        key = str(icon_name).strip().lower()
        if key in ICON_LIBRARY:
            if key in {"clear-day", "clear-night"}:
                return f"clear-{period_suffix}.png"
            if key in {"partly-cloudy-day", "partly-cloudy-night"}:
                return f"partly-cloudy-{period_suffix}.png"
            return ICON_LIBRARY[key]
        if not key.endswith(".png"):
            candidate = f"{key}.png"
            if os.path.isfile(os.path.join(LOCAL_ICONS_DIR, candidate)):
                return candidate

    return f"partly-cloudy-{period_suffix}.png"


def build_icon_url(icon_name=None, conditions=None, is_night: bool = False) -> str:
    filename = resolve_icon_filename(
        icon_name=icon_name, conditions=conditions, is_night=is_night
    )
    local_uri = get_local_icon_data_uri(filename)
    if local_uri:
        return local_uri
    return f"{ICON_BASE_URL}{filename}"


logo_b64 = get_logo_base64(LOGO_PATH)
logo_html = (
    f'<img src="data:image/png;base64,{logo_b64}" alt="Logo" '
    'style="height:64px;width:auto;object-fit:contain;border-radius:10px;"/>'
    if logo_b64
    else ""
)

st.markdown(
    f"""
    <style>
      [data-testid="stAppViewContainer"],
      [data-testid="stHeader"],
      .main {{
        background-color: #f3f5f8 !important;
        color: #0f172a !important;
      }}
      .main .block-container {{
        padding-top: 0.4rem !important;
      }}
      .main h1, .main h2, .main h3, .main p, .main label, .main .stMarkdown {{
        color: #0f172a !important;
      }}
      div[data-testid="stSelectbox"] > div > div {{
        background-color: #ffffff !important;
        color: #0f172a !important;
        border-radius: 10px !important;
      }}
      .top-brand-bar {{
        position: relative;
        width: 100%;
        margin-top: -2.2rem;
        padding: 0 0 6px 0;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 16px;
      }}
      .top-brand-title {{
        font-size: 38px;
        font-weight: 800;
        color: #0f172a;
        letter-spacing: -0.5px;
        line-height: 1;
      }}
    </style>
    <div class="top-brand-bar">
      <span class="top-brand-title">Previsão do Tempo</span>
      {logo_html}
    </div>
    """,
    unsafe_allow_html=True,
)

MESES_PT = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}

MESES_CURTO_PT = {
    1: "jan.",
    2: "fev.",
    3: "mar.",
    4: "abr.",
    5: "mai.",
    6: "jun.",
    7: "jul.",
    8: "ago.",
    9: "set.",
    10: "out.",
    11: "nov.",
    12: "dez.",
}

DIAS_SEMANA_PT = {
    0: "seg.",
    1: "ter.",
    2: "qua.",
    3: "qui.",
    4: "sex.",
    5: "sáb.",
    6: "dom.",
}

CONDICOES_PT = {
    "Clear": "Limpo",
    "Partially cloudy": "Parcialmente nublado",
    "Overcast": "Nublado",
    "Rain, Partially cloudy": "Chuva e nuvens",
    "Rain, Overcast": "Chuvoso",
    "Rain": "Chuva",
    "Thunderstorm": "Tempestade",
    "Snow": "Neve",
    "Fog": "Neblina",
}


def c_to_f(val):
    if pd.isna(val):
        return None
    return (float(val) * 9 / 5) + 32


def convert_temp(val, unit: str):
    if pd.isna(val):
        return None
    return c_to_f(val) if unit == "°F" else float(val)


def fmt_temp(val, unit: str, decimals: int = 0) -> str:
    v = convert_temp(val, unit)
    if v is None:
        return "—"
    return f"{v:.{decimals}f}°"


def traduza_condicao(cond: str) -> str:
    if not cond or pd.isna(cond):
        return "—"
    partes = [p.strip() for p in str(cond).split(",")]
    traduzidas = [CONDICOES_PT.get(p, p) for p in partes]
    return ", ".join(traduzidas)


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return cur.fetchone() is not None


def get_now_naive(tz_name: str | None) -> pd.Timestamp:
    tz_str = (
        str(tz_name).strip()
        if tz_name and str(tz_name).strip()
        else "America/Sao_Paulo"
    )
    try:
        now_tz = pd.Timestamp.now(tz=ZoneInfo(tz_str))
        return now_tz.tz_localize(None)
    except Exception:
        return pd.Timestamp.now()


def select_closest_hour_row(df_h: pd.DataFrame, now_ts: pd.Timestamp):
    if df_h.empty or "dt_completa" not in df_h.columns:
        return None
    valid = df_h.dropna(subset=["dt_completa"]).copy()
    if valid.empty:
        return None
    valid["diff_sec"] = (valid["dt_completa"] - now_ts).abs().dt.total_seconds()
    return valid.sort_values("diff_sec", ascending=True).iloc[0]


@st.cache_data(ttl=60)
def load_weather_tables(db_path: str, mtime: float):
    conn = sqlite3.connect(db_path)
    try:
        df_loc = (
            pd.read_sql("SELECT * FROM weather_locations ORDER BY id ASC", conn)
            if table_exists(conn, "weather_locations")
            else pd.DataFrame()
        )
        df_all_daily = (
            pd.read_sql("SELECT * FROM weather_daily_forecast ORDER BY date ASC", conn)
            if table_exists(conn, "weather_daily_forecast")
            else pd.DataFrame()
        )
        df_all_alerta = (
            pd.read_sql("SELECT * FROM weather_alerts ORDER BY onset DESC", conn)
            if table_exists(conn, "weather_alerts")
            else pd.DataFrame()
        )
        df_all_horas = (
            pd.read_sql(
                "SELECT * FROM weather_hourly_forecast ORDER BY date ASC, time ASC",
                conn,
            )
            if table_exists(conn, "weather_hourly_forecast")
            else pd.DataFrame()
        )
        df_all_atual = (
            pd.read_sql(
                "SELECT * FROM weather_current_conditions ORDER BY observed_at DESC",
                conn,
            )
            if table_exists(conn, "weather_current_conditions")
            else pd.DataFrame()
        )
    finally:
        conn.close()

    return df_loc, df_all_daily, df_all_alerta, df_all_horas, df_all_atual


def run_collector_script() -> tuple[bool, str]:
    if not os.path.exists(COLETOR_PATH):
        return False, f"Coletor não encontrado em: {COLETOR_PATH}"
    try:
        proc = subprocess.run(
            [sys.executable, COLETOR_PATH],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except requests.exceptions.HTTPError as exc:
        return False, f"Erro HTTP da API: {exc}"
    except Exception as exc:
        return False, f"Erro ao executar coletor: {exc}"

    out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    if "429 Client Error" in out:
        return (
            False,
            "Limite de requisições (HTTP 429) atingido na API do Visual Crossing. "
            "Exibindo os dados já salvos no banco local.",
        )
    return proc.returncode == 0, out.strip()


def build_day_cards_html(
    dias_df: pd.DataFrame,
    hoje_date: pd.Timestamp,
    unit: str,
    fallback_highlight: str = "last",
) -> str:
    if dias_df.empty:
        return ""
    cards = []
    hoje_mask = dias_df["data_dt"].dt.normalize() == hoje_date
    tem_hoje_na_lista = bool(hoje_mask.any())
    fallback_idx = len(dias_df) - 1 if fallback_highlight == "last" else 0

    for idx, (_, r_dia) in enumerate(dias_df.iterrows()):
        eh_dia_hoje = r_dia["data_dt"].normalize() == hoje_date
        is_hoje = eh_dia_hoje or (
            (not tem_hoje_na_lista) and fallback_highlight != "none" and idx == fallback_idx
        )
        active_cls = "day-card active" if is_hoje else "day-card"
        d_sem = r_dia["Dia_Semana"]
        d_num = r_dia["data_dt"].day
        ico_url = build_icon_url(
            icon_name=r_dia.get("icon"),
            conditions=r_dia.get("conditions"),
            is_night=False,
        )
        d_max = fmt_temp(r_dia.get("tempmax"), unit)
        d_min = fmt_temp(r_dia.get("tempmin"), unit)
        d_data_fmt = html.escape(str(r_dia.get("Data_Formatada", "")))
        d_cond = html.escape(traduza_condicao(r_dia.get("conditions")))
        d_umid = (
            f"{float(r_dia['humidity']):.0f}%"
            if pd.notna(r_dia.get("humidity"))
            else "—"
        )
        d_chuva_prob = (
            f"{float(r_dia['precipprob']):.0f}%"
            if pd.notna(r_dia.get("precipprob"))
            else "0%"
        )
        day_tooltip = html.escape(
            f"<strong>{d_data_fmt} ({d_sem})</strong><br/>"
            f"Máx: <b>{d_max}</b> • Mín: <b>{d_min}</b><br/>"
            f"Chuva: {d_chuva_prob} • Umidade: {d_umid}<br/>"
            f"{d_cond}",
            quote=True,
        )
        cards.append(
            f"""
          <div class="{active_cls}" data-tooltip="{day_tooltip}">
            <div class="day-name">{d_sem} {d_num}</div>
            <img src="{ico_url}" width="32" height="32" alt="clima"/>
            <div class="day-temps"><strong>{d_max}</strong> <span>{d_min}</span></div>
          </div>
          """
        )
    return "".join(cards)


def build_hourly_curve_svg(horas_df: pd.DataFrame, unit: str) -> str:
    if horas_df.empty or "temp" not in horas_df.columns:
        return (
            "<div style='color:#64748b;font-size:13px;padding:24px;'>"
            "Sem dados horários disponíveis.</div>"
        )

    df_c = horas_df.copy().reset_index(drop=True)
    temps = [convert_temp(v, unit) for v in df_c["temp"]]
    valid_t = [t for t in temps if t is not None]
    if not valid_t:
        return ""

    t_min = min(valid_t)
    t_max = max(valid_t)
    span = max(t_max - t_min, 2.0)

    w = 620
    h = 155
    pad_x = 36
    top_y = 32
    bot_y = 95
    n = len(df_c)
    step_x = (w - 2 * pad_x) / max(n - 1, 1)

    pts = []
    for i, t in enumerate(temps):
        x = pad_x + i * step_x
        norm = ((t if t is not None else t_min) - t_min) / span
        y = bot_y - norm * (bot_y - top_y)
        pts.append((x, y, t))

    line_d = f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        x0, y0, _ = pts[i]
        x1, y1, _ = pts[i + 1]
        cx = (x0 + x1) / 2
        line_d += f" C {cx:.1f} {y0:.1f}, {cx:.1f} {y1:.1f}, {x1:.1f} {y1:.1f}"

    area_d = (
        line_d
        + f" L {pts[-1][0]:.1f} {bot_y + 16} L {pts[0][0]:.1f} {bot_y + 16} Z"
    )

    labels_svg = []
    hover_targets = []
    col_w = (w - 2 * pad_x) / max(n, 1)

    for i, (x, y, t) in enumerate(pts):
        row = df_c.iloc[i]
        hora_txt = html.escape(str(row.get("Hora_Formatada", "")))
        data_txt = html.escape(str(row.get("Data_Formatada", "")))
        prob_val = row.get("precipprob")
        prob_num = float(prob_val) if pd.notna(prob_val) else 0.0
        precip_val = row.get("precip")
        precip_num = float(precip_val) if pd.notna(precip_val) else 0.0
        umid_val = row.get("humidity")
        umid_txt = f"{float(umid_val):.0f}%" if pd.notna(umid_val) else "—"
        sens_txt = fmt_temp(row.get("feelslike"), unit, decimals=1)
        cond_txt = html.escape(traduza_condicao(row.get("conditions")))
        temp_txt = f"{t:.0f}°" if t is not None else "—"
        temp_det = f"{t:.1f} {unit}" if t is not None else "—"

        tooltip_html = (
            f"<strong>{data_txt} • {hora_txt}</strong><br/>"
            f"🌡️ Temp: <b>{temp_det}</b> (Sensação: {sens_txt})<br/>"
            f"💧 Chuva: {prob_num:.0f}% ({precip_num:.1f} mm)<br/>"
            f"💦 Humidade: {umid_txt} • {cond_txt}"
        )
        tooltip_attr = html.escape(tooltip_html, quote=True)

        labels_svg.append(
            f'<text x="{x:.1f}" y="{y - 10:.1f}" text-anchor="middle" '
            f'font-size="12.5" font-weight="600" fill="#475569">{temp_txt}</text>'
        )
        if prob_num > 0:
            labels_svg.append(
                f'<text x="{x:.1f}" y="128" text-anchor="middle" '
                f'font-size="11.5" font-weight="600" fill="#0284c7">💧{prob_num:.0f}%</text>'
            )
        labels_svg.append(
            f'<text x="{x:.1f}" y="148" text-anchor="middle" '
            f'font-size="11.5" font-weight="500" fill="#475569">{hora_txt}</text>'
        )

        rx = max(x - col_w / 2, 0)
        hover_targets.append(
            f'<g class="hover-point" data-tooltip="{tooltip_attr}">'
            f'<line class="guide-line" x1="{x:.1f}" y1="12" x2="{x:.1f}" y2="{bot_y + 14}" '
            f'stroke="#94a3b8" stroke-width="1" stroke-dasharray="3,3"/>'
            f'<circle class="point-dot" cx="{x:.1f}" cy="{y:.1f}" r="5" '
            f'fill="#ef4444" stroke="#ffffff" stroke-width="2"/>'
            f'<rect x="{rx:.1f}" y="0" width="{col_w:.1f}" height="{h}" fill="transparent"/>'
            f"</g>"
        )

    return f"""
  <svg viewBox="0 0 {w} {h}" width="100%" height="155" preserveAspectRatio="none">
    <defs>
      <linearGradient id="tempFill" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stop-color="#fde68a" stop-opacity="0.45"/>
        <stop offset="55%" stop-color="#fca5a5" stop-opacity="0.55"/>
        <stop offset="100%" stop-color="#fdba74" stop-opacity="0.42"/>
      </linearGradient>
      <linearGradient id="tempStroke" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stop-color="#f59e0b"/>
        <stop offset="55%" stop-color="#ef4444"/>
        <stop offset="100%" stop-color="#f97316"/>
      </linearGradient>
    </defs>
    <path d="{area_d}" fill="url(#tempFill)"/>
    <path d="{line_d}" fill="none" stroke="url(#tempStroke)" stroke-width="2.5" stroke-linecap="round"/>
    {''.join(labels_svg)}
    {''.join(hover_targets)}
  </svg>
  """


def build_rain_bars_svg(horas_df: pd.DataFrame) -> str:
    if horas_df.empty:
        return ""
    df_r = horas_df.copy().reset_index(drop=True)
    precips = [
        float(v) if pd.notna(v) else 0.0
        for v in (df_r["precip"] if "precip" in df_r.columns else [0] * len(df_r))
    ]
    max_p = max(max(precips), 0.5)
    n = len(df_r)

    w = 340
    h = 96
    pad_x = 14
    base_y = 72
    max_bar_h = 44
    min_rain_bar_h = 12
    step = (w - 2 * pad_x) / max(n, 1)

    rects = []
    labels = []
    for i, val in enumerate(precips):
        row = df_r.iloc[i]
        hora_txt = str(row.get("Hora_Formatada", ""))
        data_txt = str(row.get("Data_Formatada", ""))
        prob_v = row.get("precipprob")
        prob_num = float(prob_v) if pd.notna(prob_v) else 0.0

        gap = 3 if n <= 12 else 1.5
        bw = max(step - gap, 4)
        x = pad_x + i * step + (step - bw) / 2

        if val > 0:
            scaled_h = (val / max_p) * max_bar_h
            bh = max(scaled_h, min_rain_bar_h)
            color = "#2563eb"
            stroke_attr = ' stroke="#1d4ed8" stroke-width="0.8"'
            bar_y = base_y - bh
            labels.append(
                f'<text x="{x + bw / 2:.1f}" y="{bar_y - 4:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="700" fill="#1d4ed8">{val:.1f}</text>'
            )
        else:
            bh = 2.5
            color = "#cbd5e1"
            stroke_attr = ""
            bar_y = base_y - bh

        tooltip_html = (
            f"<strong>{html.escape(data_txt)} • {html.escape(hora_txt)}</strong><br/>"
            f"🌧️ Precipitação: <b>{val:.1f} mm</b><br/>"
            f"💧 Probabilidade: {prob_num:.0f}%"
        )
        tooltip_attr = html.escape(tooltip_html, quote=True)
        rects.append(
            f'<g class="rain-bar-group" data-tooltip="{tooltip_attr}">'
            f'<rect class="rain-bar" x="{x:.1f}" y="{bar_y:.1f}" width="{bw:.1f}" '
            f'height="{bh:.1f}" rx="2.5" fill="{color}"{stroke_attr}/>'
            f'<rect x="{pad_x + i * step:.1f}" y="6" width="{step:.1f}" height="{base_y - 6}" fill="transparent"/>'
            f"</g>"
        )

    h_ini = html.escape(str(df_r.iloc[0].get("Hora_Formatada", "Agora")))
    h_meio = html.escape(str(df_r.iloc[len(df_r) // 2].get("Hora_Formatada", "")))
    h_fim = html.escape(str(df_r.iloc[-1].get("Hora_Formatada", "")))

    return f"""
  <svg viewBox="0 0 {w} {h}" width="100%" height="96">
    <line x1="{pad_x}" y1="{base_y}" x2="{w - pad_x}" y2="{base_y}"
          stroke="#93c5fd" stroke-width="1.5" stroke-dasharray="3,3"/>
    {''.join(rects)}
    {''.join(labels)}
    <text x="{pad_x}" y="90" font-size="11" fill="#475569" font-weight="500">{h_ini}</text>
    <text x="{w/2:.1f}" y="90" text-anchor="middle" font-size="11" fill="#475569" font-weight="500">{h_meio}</text>
    <text x="{w - pad_x}" y="90" text-anchor="end" font-size="11" fill="#475569" font-weight="500">{h_fim}</text>
  </svg>
  """


# --- BARRA LATERAL: ATUALIZAÇÃO E FILTROS ---
with st.sidebar:
    if st.button("🔄 Coletar novos dados", use_container_width=True):
        with st.spinner("Atualizando dados meteorológicos..."):
            ok, log = run_collector_script()
        if ok:
            st.cache_data.clear()
            st.success("Dados atualizados!")
            st.rerun()
        else:
            st.warning(log or "Não foi possível atualizar via API agora.")

if not os.path.exists(DB_PATH):
    st.warning(
        "O banco de dados ainda não foi encontrado. Clique em **Coletar novos dados** "
        "na barra lateral ou execute `python app/coletor.py`!"
    )
    st.stop()

db_mtime = os.path.getmtime(DB_PATH)
df_loc, df_all_daily, df_all_alerta, df_all_horas, df_all_atual = (
    load_weather_tables(DB_PATH, db_mtime)
)

# --- DROPDOWN PESQUISÁVEL DE CIDADE LOGO AO LADO DO PINO ---
loc_map = {}
loc_tz_map = {}
if not df_loc.empty:
    for _, r_loc in df_loc.iterrows():
        nome_loc = format_location_label(r_loc)
        loc_id_val = int(r_loc["id"])
        if nome_loc in loc_map and loc_map[nome_loc] != loc_id_val:
            nome_loc = f"{nome_loc} (#{loc_id_val})"
        loc_map[nome_loc] = loc_id_val
        loc_tz_map[loc_id_val] = r_loc.get("timezone")

col_pin, col_city_dd, col_spacer = st.columns([0.25, 3.2, 6.55])
with col_pin:
    st.markdown(
        "<div style='padding-top:6px;font-size:18px;'>📍</div>",
        unsafe_allow_html=True,
    )
with col_city_dd:
    if loc_map:
        opcoes_cidades = list(loc_map.keys())
        default_idx = next(
            (i for i, c in enumerate(opcoes_cidades) if "juiz de fora" in c.lower()),
            0,
        )
        cidade_sel = st.selectbox(
            "Cidade",
            options=opcoes_cidades,
            index=default_idx,
            label_visibility="collapsed",
            placeholder="Selecione ou digite o nome da cidade...",
        )
        loc_id_sel = loc_map[cidade_sel]
        tz_sel = loc_tz_map.get(loc_id_sel)
    else:
        cidade_sel = "Juiz de Fora, Minas Gerais"
        loc_id_sel = None
        tz_sel = "America/Sao_Paulo"

now_local = get_now_naive(tz_sel)
hoje_date = now_local.normalize()
inicio_7_dias_atras = hoje_date - pd.Timedelta(days=7)
inicio_7_dias_frente = hoje_date + pd.Timedelta(days=1)
fim_7_dias_frente = hoje_date + pd.Timedelta(days=7)
inicio_mes_atual = hoje_date.replace(day=1)

df = df_all_daily.copy()
if loc_id_sel is not None and "location_id" in df.columns and not df.empty:
    df = df[df["location_id"] == loc_id_sel].copy()

df_alerta = df_all_alerta.copy()
if (
    loc_id_sel is not None
    and "location_id" in df_alerta.columns
    and not df_alerta.empty
):
    df_alerta = df_alerta[df_alerta["location_id"] == loc_id_sel].copy()

df_horas = df_all_horas.copy()
if (
    loc_id_sel is not None
    and "location_id" in df_horas.columns
    and not df_horas.empty
):
    df_horas = df_horas[df_horas["location_id"] == loc_id_sel].copy()

df_atual = df_all_atual.copy()
if (
    loc_id_sel is not None
    and "location_id" in df_atual.columns
    and not df_atual.empty
):
    df_atual = df_atual[df_atual["location_id"] == loc_id_sel].copy()

if df.empty:
    st.info("O banco de dados está vazio para a cidade ou filtro aplicado.")
    st.stop()

for col in ("feelslikemax", "feelslikemin"):
    if col not in df.columns:
        df[col] = pd.NA

df["data_dt"] = pd.to_datetime(df["date"])
df["Ano"] = df["data_dt"].dt.year
df["Mês_Nome"] = df["data_dt"].dt.month.map(MESES_PT)
df["Data_Formatada"] = df["data_dt"].dt.strftime("%d/%m/%Y")
df["Dia_Semana"] = df["data_dt"].dt.dayofweek.map(DIAS_SEMANA_PT)

if not df_horas.empty:
    df_horas["data_dt"] = pd.to_datetime(df_horas["date"])
    df_horas["dt_completa"] = pd.to_datetime(
        df_horas["date"].astype(str) + " " + df_horas["time"].astype(str),
        errors="coerce",
    )
    df_horas["Ano"] = df_horas["data_dt"].dt.year
    df_horas["Mês_Nome"] = df_horas["data_dt"].dt.month.map(MESES_PT)
    df_horas["Data_Formatada"] = df_horas["data_dt"].dt.strftime("%d/%m/%Y")
    df_horas["Hora_Num"] = df_horas["dt_completa"].dt.hour
    df_horas["Hora_Formatada"] = df_horas["Hora_Num"].apply(
        lambda h: f"{int(h):02d}:00" if pd.notnull(h) else ""
    )

df_mes_ate_hoje = df[
    (df["data_dt"].dt.normalize() >= inicio_mes_atual)
    & (df["data_dt"].dt.normalize() <= hoje_date)
].sort_values("data_dt")

if df_mes_ate_hoje.empty:
    df_mes_ate_hoje = df[df["data_dt"].dt.normalize() <= hoje_date].sort_values(
        "data_dt"
    )

df_horas_mes_ate_hoje = pd.DataFrame()
if not df_horas.empty and "dt_completa" in df_horas.columns:
    df_horas_mes_ate_hoje = df_horas[
        (df_horas["dt_completa"] >= inicio_mes_atual)
        & (df_horas["dt_completa"] <= now_local)
    ].sort_values("dt_completa")

# --- FILTROS NA BARRA LATERAL ---
st.sidebar.header("🔍 Filtros de Consulta")

anos_disp = sorted(df["Ano"].unique(), reverse=True)
ano_default_idx = (
    anos_disp.index(int(now_local.year))
    if int(now_local.year) in anos_disp
    else 0
)
ano_sel = st.sidebar.selectbox("Ano:", options=anos_disp, index=ano_default_idx)
df_ano = df[df["Ano"] == ano_sel]

meses_disp = list(df_ano["Mês_Nome"].unique())
mes_atual_nome = MESES_PT.get(int(now_local.month))
meses_default = [mes_atual_nome] if mes_atual_nome in meses_disp else meses_disp
mes_sel = st.sidebar.multiselect(
    "Mês:", options=meses_disp, default=meses_default
)
df_mes = df_ano[df_ano["Mês_Nome"].isin(mes_sel)]

datas_disponiveis_periodo = df_mes[
    df_mes["data_dt"].dt.normalize() <= hoje_date
].sort_values("data_dt")
if datas_disponiveis_periodo.empty:
    datas_disponiveis_periodo = df_mes.sort_values("data_dt")

datas_disp = list(datas_disponiveis_periodo["Data_Formatada"].unique())
datas_sel = st.sidebar.multiselect(
    "Selecionar Dias Específicos:",
    options=datas_disp,
    default=datas_disp,
)

df_filtrado = (
    df_mes[df_mes["Data_Formatada"].isin(datas_sel)]
    .sort_values("data_dt")
    .copy()
)

df_horas_base = pd.DataFrame()
df_horas_filtrado = pd.DataFrame()
hora_sel = "Todas"
if not df_horas.empty:
    df_horas_base = (
        df_horas[
            (df_horas["Ano"] == ano_sel)
            & (df_horas["Mês_Nome"].isin(mes_sel))
            & (df_horas["Data_Formatada"].isin(datas_sel))
            & (df_horas["dt_completa"] <= now_local)
        ]
        .sort_values("dt_completa")
        .copy()
    )

    horas_disp = sorted(df_horas_base["Hora_Num"].dropna().unique().tolist())
    opcoes_hora = ["Todas"] + [f"{int(h):02d}:00" for h in horas_disp]
    hora_sel = st.sidebar.selectbox("Hora:", options=opcoes_hora, index=0)

    if hora_sel != "Todas":
        hora_int = int(hora_sel.split(":")[0])
        df_horas_filtrado = df_horas_base[
            df_horas_base["Hora_Num"] == hora_int
        ].copy()
    else:
        df_horas_filtrado = df_horas_base

unidade = st.sidebar.radio("Unidade de Temperatura:", ["°C", "°F"], index=0)

# --- PREPARA DADOS PARA O PAINEL SUPERIOR ---
hoje_rows = df[df["data_dt"].dt.normalize() == hoje_date]
if not hoje_rows.empty:
    dia_ref = hoje_rows.iloc[0]
elif not df_mes_ate_hoje.empty:
    dia_ref = df_mes_ate_hoje.iloc[-1]
else:
    dia_ref = df.iloc[-1]

if hora_sel != "Todas" and not df_horas_filtrado.empty:
    hora_ref = df_horas_filtrado.sort_values(
        "dt_completa", ascending=False
    ).iloc[0]
elif not df_horas_mes_ate_hoje.empty:
    hora_ref = select_closest_hour_row(df_horas_mes_ate_hoje, now_local)
elif not df_horas.empty:
    hora_ref = select_closest_hour_row(df_horas, now_local)
else:
    hora_ref = None

curr_ref = df_atual.iloc[0] if not df_atual.empty else None

ref_hour_num = (
    int(hora_ref["Hora_Num"])
    if hora_ref is not None and "Hora_Num" in hora_ref and pd.notna(hora_ref["Hora_Num"])
    else int(now_local.hour)
)
is_night_now = ref_hour_num < 6 or ref_hour_num >= 18

temp_principal = (
    hora_ref["temp"]
    if hora_ref is not None and "temp" in hora_ref and pd.notna(hora_ref["temp"])
    else (
        curr_ref["temp"]
        if curr_ref is not None
        and "temp" in curr_ref
        and pd.notna(curr_ref["temp"])
        else dia_ref.get("tempmax")
    )
)
cond_principal = traduza_condicao(
    hora_ref["conditions"]
    if hora_ref is not None
    and "conditions" in hora_ref
    and pd.notna(hora_ref["conditions"])
    else dia_ref.get("conditions")
)
icon_principal = build_icon_url(
    icon_name=(
        hora_ref["icon"]
        if hora_ref is not None and "icon" in hora_ref and pd.notna(hora_ref["icon"])
        else dia_ref.get("icon")
    ),
    conditions=(
        hora_ref["conditions"]
        if hora_ref is not None
        and "conditions" in hora_ref
        and pd.notna(hora_ref["conditions"])
        else dia_ref.get("conditions")
    ),
    is_night=is_night_now,
)

if hora_sel != "Todas" and hora_ref is not None and "Hora_Formatada" in hora_ref:
    hora_rotulo = str(hora_ref["Hora_Formatada"])
else:
    hora_rotulo = now_local.strftime("%H:%M")

temp_num = convert_temp(temp_principal, unidade)
temp_str = f"{temp_num:.0f}" if temp_num is not None else "—"
tmax_str = fmt_temp(dia_ref.get("tempmax"), unidade)
tmin_str = fmt_temp(dia_ref.get("tempmin"), unidade)

dias_card_7d_atras = (
    df[
        (df["data_dt"].dt.normalize() >= inicio_7_dias_atras)
        & (df["data_dt"].dt.normalize() <= hoje_date)
    ]
    .drop_duplicates(subset=["date"])
    .sort_values("data_dt")
)

if dias_card_7d_atras.empty:
    dias_card_7d_atras = (
        df[df["data_dt"].dt.normalize() <= hoje_date]
        .drop_duplicates(subset=["date"])
        .sort_values("data_dt", ascending=False)
        .head(8)
        .sort_values("data_dt")
    )

dias_cards_atras_html = build_day_cards_html(
    dias_card_7d_atras, hoje_date, unidade, fallback_highlight="last"
)

# Datas futuras: sempre 7 dias à frente a contar da data de hoje (hoje + 1 até hoje + 7)
dias_card_7d_frente = (
    df[
        (df["data_dt"].dt.normalize() >= inicio_7_dias_frente)
        & (df["data_dt"].dt.normalize() <= fim_7_dias_frente)
    ]
    .drop_duplicates(subset=["date"])
    .sort_values("data_dt")
    .head(7)
)

if dias_card_7d_frente.empty and not df_horas.empty:
    fut_h = df_horas[
        (df_horas["data_dt"].dt.normalize() >= inicio_7_dias_frente)
        & (df_horas["data_dt"].dt.normalize() <= fim_7_dias_frente)
    ].copy()
    if not fut_h.empty:
        agg_dict = {
            "tempmax": ("temp", "max"),
            "tempmin": ("temp", "min"),
            "humidity": ("humidity", "mean"),
            "precipprob": ("precipprob", "max"),
            "icon": ("icon", "first"),
            "conditions": ("conditions", "first"),
            "data_dt": ("data_dt", "first"),
        }
        safe_agg = {
            k: (col, fn)
            for k, (col, fn) in agg_dict.items()
            if col in fut_h.columns
        }
        if safe_agg and "date" in fut_h.columns:
            df_h_days = (
                fut_h.sort_values("dt_completa")
                .groupby("date", as_index=False)
                .agg(**safe_agg)
            )
            df_h_days["data_dt"] = pd.to_datetime(df_h_days["data_dt"])
            df_h_days["Data_Formatada"] = df_h_days["data_dt"].dt.strftime("%d/%m/%Y")
            df_h_days["Dia_Semana"] = df_h_days["data_dt"].dt.dayofweek.map(DIAS_SEMANA_PT)
            dias_card_7d_frente = df_h_days.sort_values("data_dt").head(7)

dias_cards_frente_html = build_day_cards_html(
    dias_card_7d_frente, hoje_date, unidade, fallback_highlight="none"
)

n_cols_atras = max(len(dias_card_7d_atras), 1)
n_cols_frente = max(len(dias_card_7d_frente), 1)

if dias_cards_frente_html:
    future_days_section_html = f"""
    <div class="future-section">
      <div class="future-section-title">Datas futuras</div>
      <div class="days-row days-row-future">
        {dias_cards_frente_html}
      </div>
    </div>
    """
else:
    future_days_section_html = """
    <div class="future-section">
      <div class="future-section-title">Datas futuras</div>
      <div class="future-empty">Nenhuma data futura disponível no banco ainda.</div>
    </div>
    """

curva_df = pd.DataFrame()
if not df_horas_mes_ate_hoje.empty:
    curva_df = df_horas_mes_ate_hoje.sort_values("dt_completa").tail(8)
elif not df_horas.empty:
    curva_df = df_horas.sort_values("dt_completa").tail(8)

svg_curva = build_hourly_curve_svg(curva_df, unidade)
svg_chuva = build_rain_bars_svg(curva_df)

precip_val = (
    hora_ref.get("precip")
    if hora_ref is not None and "precip" in hora_ref
    else dia_ref.get("precip", 0)
)
precip_titulo = (
    f"Precipitação registrada: {float(precip_val):.1f} mm."
    if pd.notna(precip_val) and float(precip_val) > 0
    else "Sem previsão de chuva forte agora."
)

if not df_alerta.empty:
    alerta_top = df_alerta.iloc[0]
    alerta_ev = html.escape(
        str(alerta_top.get("event") or "Alerta Meteorológico")
    )
    onset_raw = str(alerta_top.get("onset") or "")
    try:
        dt_on = pd.to_datetime(onset_raw)
        alerta_sub = (
            f"De {DIAS_SEMANA_PT[dt_on.dayofweek]}, {MESES_CURTO_PT[dt_on.month]}"
            f" {dt_on.day}, {dt_on.strftime('%H:%M')}"
        )
    except Exception:
        alerta_sub = html.escape(onset_raw)
    alerta_desc = html.escape(str(alerta_top.get("description") or ""))
    if len(alerta_desc) > 260:
        alerta_desc = alerta_desc[:260] + "..."
else:
    alerta_ev = "Sem alertas ativos"
    alerta_sub = "Monitoramento INMET / Visual Crossing"
    alerta_desc = "Nenhum aviso meteorológico severo registrado para o período."

vis_val = (
    hora_ref.get("visibility")
    if hora_ref is not None and "visibility" in hora_ref
    else dia_ref.get("visibility")
)
vis_str = f"{float(vis_val):.0f}" if pd.notna(vis_val) else "20"
vis_status = (
    "Excelente" if (pd.isna(vis_val) or float(vis_val) >= 10) else "Moderada"
)

press_val = (
    hora_ref.get("pressure")
    if hora_ref is not None and "pressure" in hora_ref
    else dia_ref.get("pressure")
)
press_str = f"{float(press_val):.0f}" if pd.notna(press_val) else "1013"

umid_val = (
    hora_ref.get("humidity")
    if hora_ref is not None and "humidity" in hora_ref
    else dia_ref.get("humidity")
)
umid_str = f"{float(umid_val):.0f}" if pd.notna(umid_val) else "—"
umid_status = (
    "Confortável"
    if pd.notna(umid_val) and 40 <= float(umid_val) <= 70
    else ("Alta" if pd.notna(umid_val) and float(umid_val) > 70 else "Baixa")
)

fmax_str = fmt_temp(dia_ref.get("feelslikemax"), unidade)
fmin_str = fmt_temp(dia_ref.get("feelslikemin"), unidade)

tt_vis = html.escape(
    f"<strong>Visibilidade: {vis_str} km</strong><br/>Estado: {vis_status}",
    quote=True,
)
tt_press = html.escape(
    f"<strong>Pressão Atmosférica: {press_str} hPa</strong><br/>Tendência: Aumento",
    quote=True,
)
tt_umid = html.escape(
    f"<strong>Humidade Relativa: {umid_str}%</strong><br/>Nível: {umid_status}",
    quote=True,
)
tt_sens = html.escape(
    f"<strong>Sensação Térmica do Dia</strong><br/>Máxima: {fmax_str} • Mínima: {fmin_str}",
    quote=True,
)

btn_f_cls = "unit-btn active" if unidade == "°F" else "unit-btn"
btn_c_cls = "unit-btn active" if unidade == "°C" else "unit-btn"
cidade_esc = html.escape(cidade_sel)

dashboard_html = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{
    box-sizing: border-box;
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
  }}
  body {{
    margin: 0;
    padding: 4px 2px 16px 2px;
    background: transparent;
    color: #0f172a;
    position: relative;
  }}
  .main-grid {{
    display: grid;
    grid-template-columns: 2.15fr 1.35fr 1.02fr;
    gap: 16px;
    align-items: stretch;
  }}
  .card {{
    background: #ffffff;
    border-radius: 16px;
    box-shadow: 0 2px 12px rgba(15, 23, 42, 0.07);
    border: 1px solid #e5eaf1;
    overflow: visible;
  }}
  .hero-top {{
    background: linear-gradient(180deg, #f3f7fc 0%, #eef4fb 100%);
    padding: 18px 22px 16px 22px;
    border-radius: 16px 16px 0 0;
  }}
  .hero-header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
  }}
  .hero-city {{
    font-size: 15px;
    font-weight: 700;
    color: #0f172a;
  }}
  .hero-city span {{
    font-weight: 600;
    margin-left: 8px;
    color: #1e293b;
  }}
  .hero-updated {{
    font-size: 12px;
    color: #64748b;
    margin-top: 2px;
  }}
  .unit-switch {{
    display: inline-flex;
    background: #ffffff;
    border-radius: 8px;
    padding: 2px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.08);
  }}
  .unit-btn {{
    padding: 5px 11px;
    font-size: 13px;
    font-weight: 700;
    border-radius: 6px;
    color: #475569;
  }}
  .unit-btn.active {{
    background: #52525b;
    color: #ffffff;
  }}
  .hero-main {{
    display: flex;
    align-items: center;
    gap: 18px;
    margin: 14px 0 16px 0;
  }}
  .hero-temp-wrap {{
    display: flex;
    align-items: flex-start;
    color: #0f172a;
  }}
  .hero-temp-num {{
    font-size: 56px;
    font-weight: 700;
    line-height: 1;
    letter-spacing: -2px;
  }}
  .hero-temp-unit {{
    font-size: 22px;
    font-weight: 700;
    margin-top: 4px;
    margin-left: 2px;
  }}
  .hero-cond-title {{
    font-size: 18px;
    font-weight: 700;
    color: #0f172a;
  }}
  .hero-cond-range {{
    font-size: 14px;
    color: #334155;
    margin-top: 4px;
    font-weight: 500;
  }}
  .days-row {{
    display: grid;
    grid-template-columns: repeat({n_cols_atras}, 1fr);
    gap: 8px;
  }}
  .days-row-future {{
    grid-template-columns: repeat({n_cols_frente}, 1fr);
  }}
  .future-section {{
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px dashed #cbd5e1;
  }}
  .future-section-title {{
    font-size: 12px;
    font-weight: 700;
    color: #475569;
    letter-spacing: 0.2px;
    margin-bottom: 8px;
  }}
  .future-empty {{
    font-size: 12px;
    color: #64748b;
    padding: 8px 4px;
  }}
  .day-card {{
    text-align: center;
    padding: 8px 4px;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.55);
    cursor: pointer;
    transition: transform 0.12s ease, box-shadow 0.12s ease, background 0.12s ease;
  }}
  .day-card:hover {{
    background: #ffffff;
    transform: translateY(-2px);
    box-shadow: 0 4px 10px rgba(15, 23, 42, 0.08);
  }}
  .day-card.active {{
    background: #ffffff;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.06);
  }}
  .day-name {{
    font-size: 12.5px;
    color: #334155;
    font-weight: 500;
    margin-bottom: 4px;
  }}
  .day-temps {{
    font-size: 12.5px;
    color: #0f172a;
    margin-top: 4px;
  }}
  .day-temps span {{
    color: #64748b;
    margin-left: 2px;
  }}
  .hero-bottom {{
    background: #ffffff;
    padding: 12px 18px 12px 18px;
    border-radius: 0 0 16px 16px;
  }}
  .mid-col {{
    display: flex;
    flex-direction: column;
    gap: 16px;
  }}
  .mid-card-head {{
    background: #f3f7fc;
    padding: 14px 18px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-radius: 16px 16px 0 0;
  }}
  .mid-head-left {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .mid-title {{
    font-size: 14.5px;
    font-weight: 700;
    color: #0f172a;
  }}
  .mid-sub {{
    font-size: 12.5px;
    color: #475569;
    margin-top: 2px;
  }}
  .mid-card-body {{
    padding: 14px 18px;
    background: #ffffff;
    font-size: 13px;
    line-height: 1.48;
    color: #1e293b;
    border-radius: 0 0 16px 16px;
  }}
  .right-card {{
    padding: 16px 18px 20px 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 12px;
  }}
  .metric-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 6px 8px;
    border-radius: 10px;
    cursor: pointer;
    transition: background 0.15s ease;
  }}
  .metric-row:hover {{
    background: #f8fafc;
  }}
  .metric-label {{
    font-size: 13px;
    color: #334155;
    font-weight: 500;
  }}
  .metric-val {{
    font-size: 21px;
    font-weight: 700;
    color: #0f172a;
    line-height: 1.15;
    margin: 2px 0;
  }}
  .metric-val small {{
    font-size: 12px;
    font-weight: 500;
    color: #475569;
  }}
  .metric-status {{
    font-size: 12.5px;
    font-weight: 700;
    color: #0f172a;
  }}

  .hover-point {{
    cursor: pointer;
  }}
  .hover-point .guide-line,
  .hover-point .point-dot {{
    opacity: 0;
    transition: opacity 0.12s ease;
  }}
  .hover-point:hover .guide-line,
  .hover-point:hover .point-dot {{
    opacity: 1;
  }}
  .rain-bar-group {{
    cursor: pointer;
  }}
  .rain-bar-group:hover .rain-bar {{
    filter: brightness(0.85);
  }}

  #weather-tooltip {{
    position: fixed;
    z-index: 9999;
    pointer-events: none;
    background: rgba(15, 23, 42, 0.94);
    color: #f8fafc;
    padding: 8px 12px;
    border-radius: 8px;
    font-size: 12px;
    line-height: 1.45;
    box-shadow: 0 8px 20px rgba(15, 23, 42, 0.22);
    border: 1px solid rgba(255, 255, 255, 0.12);
    opacity: 0;
    transform: translateY(4px);
    transition: opacity 0.12s ease, transform 0.12s ease;
    max-width: 260px;
  }}
  #weather-tooltip.visible {{
    opacity: 1;
    transform: translateY(0);
  }}

  @media (max-width: 1050px) {{
    .main-grid {{
      grid-template-columns: 1fr;
    }}
  }}
</style>
</head>
<body>

  <div id="weather-tooltip"></div>

  <div class="main-grid">
    <!-- CARD ESQUERDO -->
    <div class="card">
      <div class="hero-top">
        <div class="hero-header">
          <div>
            <div class="hero-city">{cidade_esc} <span>{html.escape(hora_rotulo)}</span></div>
            <div class="hero-updated">Sensação térmica do dia: {fmin_str} a {fmax_str}</div>
          </div>
          <div class="unit-switch">
            <div class="{btn_f_cls}">°F</div>
            <div class="{btn_c_cls}">°C</div>
          </div>
        </div>

        <div class="hero-main">
          <img src="{icon_principal}" width="66" height="66" alt="ícone clima" />
          <div class="hero-temp-wrap">
            <span class="hero-temp-num">{temp_str}</span>
            <span class="hero-temp-unit">{unidade}</span>
          </div>
          <div>
            <div class="hero-cond-title">{html.escape(cond_principal)}</div>
            <div class="hero-cond-range">A {tmax_str} &nbsp; M {tmin_str}</div>
          </div>
        </div>

        <div class="days-row">
          {dias_cards_atras_html}
        </div>

        {future_days_section_html}
      </div>

      <div class="hero-bottom">
        {svg_curva}
      </div>
    </div>

    <!-- COLUNA CENTRAL -->
    <div class="mid-col">
      <div class="card">
        <div class="mid-card-head">
          <div class="mid-head-left">
            <span style="font-size:26px;">☔</span>
            <div class="mid-title">{html.escape(precip_titulo)}</div>
          </div>
          <span style="color:#475569;font-weight:700;">›</span>
        </div>
        <div class="mid-card-body" style="padding-top:10px;padding-bottom:8px;">
          {svg_chuva}
        </div>
      </div>

      <div class="card" style="flex:1;">
        <div class="mid-card-head">
          <div class="mid-head-left">
            <div style="width:36px;height:36px;border-radius:10px;background:#facc15;display:flex;align-items:center;justify-content:center;font-size:20px;">⚠️</div>
            <div>
              <div class="mid-title">{alerta_ev}</div>
              <div class="mid-sub">{alerta_sub}</div>
            </div>
          </div>
          <span style="color:#475569;font-weight:700;">›</span>
        </div>
        <div class="mid-card-body">
          {alerta_desc}
        </div>
      </div>
    </div>

    <!-- COLUNA DIREITA -->
    <div class="card right-card">
      <div class="metric-row" data-tooltip="{tt_vis}">
        <div>
          <div class="metric-label">Visibilidade</div>
          <div class="metric-val">{vis_str} <small>km</small></div>
          <div class="metric-status">{vis_status}</div>
        </div>
        <svg width="74" height="44" viewBox="0 0 76 44">
          <rect x="28" y="4" width="20" height="4" rx="2" fill="#86efac"/>
          <rect x="22" y="13" width="32" height="4" rx="2" fill="#4ade80"/>
          <rect x="16" y="22" width="44" height="4" rx="2" fill="#22c55e"/>
          <rect x="10" y="31" width="56" height="4" rx="2" fill="#16a34a"/>
          <rect x="4" y="40" width="68" height="4" rx="2" fill="#15803d"/>
        </svg>
      </div>

      <div class="metric-row" data-tooltip="{tt_press}">
        <div>
          <div class="metric-label">Pressão</div>
          <div class="metric-val">{press_str} <small>hPa</small></div>
          <div class="metric-status">Aumento</div>
        </div>
        <svg width="74" height="40" viewBox="0 0 76 40">
          <path d="M 6 24 Q 36 22 70 16" fill="none" stroke="#e2e8f0" stroke-width="5" stroke-linecap="round"/>
          <path d="M 6 24 Q 32 23 52 19" fill="none" stroke="#818cf8" stroke-width="5" stroke-linecap="round"/>
          <circle cx="52" cy="19" r="5" fill="#7c3aed" stroke="#ffffff" stroke-width="2"/>
        </svg>
      </div>

      <div class="metric-row" data-tooltip="{tt_umid}">
        <div>
          <div class="metric-label">Umidade</div>
          <div class="metric-val">{umid_str}<small>%</small></div>
          <div class="metric-status">{umid_status}</div>
        </div>
        <svg width="66" height="62" viewBox="0 0 68 64">
          <path d="M 16 52 A 22 22 0 1 1 52 52" fill="none" stroke="#e2e8f0" stroke-width="4.5" stroke-linecap="round"/>
          <path d="M 16 52 A 22 22 0 0 1 12 34" fill="none" stroke="#65a30d" stroke-width="4.5" stroke-linecap="round"/>
          <circle cx="12" cy="34" r="4.5" fill="#65a30d" stroke="#ffffff" stroke-width="1.5"/>
        </svg>
      </div>

      <div class="metric-row" data-tooltip="{tt_sens}">
        <div>
          <div class="metric-label">Sensação Máx/Mín</div>
          <div class="metric-val" style="font-size:17px;">{fmax_str} <small>/ {fmin_str}</small></div>
          <div class="metric-status">Térmica</div>
        </div>
        <svg width="68" height="64" viewBox="0 0 70 66">
          <path d="M 17 53 A 22 22 0 0 1 14 25" fill="none" stroke="#65a30d" stroke-width="4.5" stroke-linecap="round"/>
          <path d="M 16 22 A 22 22 0 0 1 40 12" fill="none" stroke="#eab308" stroke-width="4.5" stroke-linecap="round"/>
          <path d="M 43 13 A 22 22 0 0 1 55 34" fill="none" stroke="#ef4444" stroke-width="4.5" stroke-linecap="round"/>
          <path d="M 55 37 A 22 22 0 0 1 50 53" fill="none" stroke="#7e22ce" stroke-width="4.5" stroke-linecap="round"/>
          <circle cx="55" cy="36" r="4.5" fill="#7e22ce" stroke="#ffffff" stroke-width="1.5"/>
        </svg>
      </div>
    </div>
  </div>

  <script>
    (function() {{
      const tooltip = document.getElementById('weather-tooltip');
      const targets = document.querySelectorAll('[data-tooltip]');

      function positionTooltip(e) {{
        const pad = 12;
        const rect = tooltip.getBoundingClientRect();
        let left = e.clientX + 14;
        let top = e.clientY + 14;

        if (left + rect.width + pad > window.innerWidth) {{
          left = e.clientX - rect.width - 14;
        }}
        if (top + rect.height + pad > window.innerHeight) {{
          top = e.clientY - rect.height - 14;
        }}
        tooltip.style.left = Math.max(pad, left) + 'px';
        tooltip.style.top = Math.max(pad, top) + 'px';
      }}

      targets.forEach(el => {{
        el.addEventListener('mouseenter', (e) => {{
          const content = el.getAttribute('data-tooltip');
          if (!content) return;
          tooltip.innerHTML = content;
          tooltip.classList.add('visible');
          positionTooltip(e);
        }});
        el.addEventListener('mousemove', positionTooltip);
        el.addEventListener('mouseleave', () => {{
          tooltip.classList.remove('visible');
        }});
      }});
    }})();
  </script>

</body>
</html>
"""

components.html(dashboard_html, height=600, scrolling=False)

# --- TABELAS E GRÁFICOS DETALHADOS ABAIXO ---
st.subheader(f"Histórico Diário ({len(df_filtrado)} dias selecionados)")

df_tab_diario = df_filtrado.copy()
if "icon" in df_tab_diario.columns:
    df_tab_diario["icon_path"] = df_tab_diario.apply(
        lambda r: build_icon_url(
            icon_name=r.get("icon"),
            conditions=r.get("conditions"),
            is_night=False,
        ),
        axis=1,
    )
if unidade == "°F":
    for c in ["tempmax", "tempmin", "feelslikemax", "feelslikemin"]:
        if c in df_tab_diario.columns:
            df_tab_diario[c] = df_tab_diario[c].apply(c_to_f)

colunas_tabela = [
    "Data_Formatada",
    "Mês_Nome",
    "tempmax",
    "tempmin",
    "feelslikemax",
    "feelslikemin",
    "humidity",
    "conditions",
    "icon_path",
]
colunas_existentes = [c for c in colunas_tabela if c in df_tab_diario.columns]

st.dataframe(
    df_tab_diario,
    column_order=colunas_existentes,
    column_config={
        "Data_Formatada": "Data",
        "Mês_Nome": "Mês",
        "tempmax": st.column_config.NumberColumn(
            f"Temp Máx ({unidade})", format=f"%.1f {unidade}"
        ),
        "tempmin": st.column_config.NumberColumn(
            f"Temp Mín ({unidade})", format=f"%.1f {unidade}"
        ),
        "feelslikemax": st.column_config.NumberColumn(
            f"Sensação Máx ({unidade})", format=f"%.1f {unidade}"
        ),
        "feelslikemin": st.column_config.NumberColumn(
            f"Sensação Mín ({unidade})", format=f"%.1f {unidade}"
        ),
        "humidity": st.column_config.NumberColumn(
            "Umidade (%)", format="%.0f%%"
        ),
        "conditions": "Condições",
        "icon_path": st.column_config.ImageColumn(
            "Ícone", help="Ícone do clima"
        ),
    },
    hide_index=True,
    use_container_width=True,
)

if not df_tab_diario.empty:
    df_grafico = df_tab_diario.sort_values("data_dt").set_index("Data_Formatada")

    st.subheader("📈 Temperaturas Máxima e Mínima")
    st.line_chart(df_grafico[["tempmax", "tempmin"]])

# --- REGISTROS POR HORA ---
st.subheader("🕒 Registros por Hora")
if df_horas_filtrado.empty:
    st.info(
        "Nenhum registro horário encontrado para os filtros de data e hora"
        " selecionados."
    )
else:
    df_tab_horas = df_horas_filtrado.sort_values(
        "dt_completa", ascending=False
    ).copy()
    if "icon" in df_tab_horas.columns:
        df_tab_horas["icon_path"] = df_tab_horas.apply(
            lambda r: build_icon_url(
                icon_name=r.get("icon"),
                conditions=r.get("conditions"),
                is_night=(
                    pd.notna(r.get("Hora_Num"))
                    and (int(r.get("Hora_Num")) < 6 or int(r.get("Hora_Num")) >= 18)
                ),
            ),
            axis=1,
        )
    if unidade == "°F":
        for c in ["temp", "feelslike"]:
            if c in df_tab_horas.columns:
                df_tab_horas[c] = df_tab_horas[c].apply(c_to_f)

    colunas_horas = [
        "Data_Formatada",
        "Hora_Formatada",
        "temp",
        "feelslike",
        "humidity",
        "precip",
        "conditions",
        "icon_path",
    ]
    colunas_horas_existentes = [
        c for c in colunas_horas if c in df_tab_horas.columns
    ]

    st.dataframe(
        df_tab_horas,
        column_order=colunas_horas_existentes,
        column_config={
            "Data_Formatada": "Data",
            "Hora_Formatada": "Hora",
            "temp": st.column_config.NumberColumn(
                f"Temp ({unidade})", format=f"%.1f {unidade}"
            ),
            "feelslike": st.column_config.NumberColumn(
                f"Sensação ({unidade})", format=f"%.1f {unidade}"
            ),
            "humidity": st.column_config.NumberColumn(
                "Umidade (%)", format="%.0f%%"
            ),
            "precip": st.column_config.NumberColumn(
                "Chuva (mm)", format="%.1f mm"
            ),
            "conditions": "Condições",
            "icon_path": st.column_config.ImageColumn(
                "Ícone", help="Ícone do clima"
            ),
        },
        hide_index=True,
        use_container_width=True,
    )

# --- ALERTAS (COLUNAS EM PORTUGUÊS) ---
if not df_alerta.empty:
    st.subheader("⚠️ Alertas Meteorológicos")
    df_alerta_pt = df_alerta.rename(
        columns={
            "event": "Evento",
            "headline": "Título",
            "description": "Descrição",
            "onset": "Início",
            "ends": "Término",
            "language": "Idioma",
            "link": "Link",
        }
    )
    colunas_alerta_pt = [
        c
        for c in [
            "Evento",
            "Título",
            "Descrição",
            "Início",
            "Término",
            "Idioma",
            "Link",
        ]
        if c in df_alerta_pt.columns
    ]
    st.dataframe(
        df_alerta_pt[colunas_alerta_pt],
        column_config={
            "Link": st.column_config.LinkColumn("Link"),
        },
        hide_index=True,
        use_container_width=True,
    )