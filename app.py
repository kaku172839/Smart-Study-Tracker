# ==============================
# Smart Study Dashboard - Ultimate (All features implemented)
# ==============================
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
import io
import json
from fpdf import FPDF
import base64
import os
import pathlib
import smtplib
from email.message import EmailMessage
from email.utils import formataddr

# -------------------------------
# Config / paths
# -------------------------------
APP_DIR = pathlib.Path.cwd()
ASSETS_DIR = APP_DIR / "assets"
SETTINGS_PATH = APP_DIR / "study_settings.json"
SAMPLE_CSV_NAME = "sample_study_data.csv"

ASSETS_DIR.mkdir(exist_ok=True)

# -------------------------------
# Page config
# -------------------------------
st.set_page_config(page_title="Smart Study Dashboard — Ultimate", layout="wide", initial_sidebar_state="expanded")

# -------------------------------
# Helper utilities
# -------------------------------
def load_persistent_settings():
    default = {
        "daily_goal": 60,
        "weekly_goal": 600,
        "monthly_goal": 2400,
        "theme": "auto",
        "saved_email": None
    }
    if SETTINGS_PATH.exists():
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            default.update(loaded)
        except Exception:
            pass
    return default

def save_persistent_settings(settings: dict):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        return True
    except Exception:
        return False

def validate_and_prepare(df: pd.DataFrame):
    required = {'Date', 'Subject', 'Duration'}
    if not required.issubset(set(df.columns)):
        missing = required - set(df.columns)
        raise ValueError(f"CSV missing required columns: {', '.join(missing)}")
    df = df.copy()
    df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
    df['Duration'] = pd.to_numeric(df['Duration'], errors='coerce')
    df = df.dropna(subset=['Date', 'Duration'])
    df['Duration'] = df['Duration'].clip(lower=0)
    if 'Notes' not in df.columns:
        df['Notes'] = ""
    df['Date'] = df['Date'].dt.normalize()
    return df

def compute_subject_totals(df):
    return df.groupby('Subject', as_index=True)['Duration'].sum().sort_values(ascending=False)

def date_range_mask(df, start_date, end_date):
    return (df['Date'] >= pd.to_datetime(start_date)) & (df['Date'] <= pd.to_datetime(end_date))

def consecutive_day_streak(dates_series):
    if dates_series.empty:
        return 0, 0
    uniq = pd.Series(sorted(pd.to_datetime(dates_series.dt.normalize().unique())))
    # compute runs
    longest = 0
    cur_run = 1
    for i in range(1, len(uniq)):
        if (uniq.iloc[i] - uniq.iloc[i-1]) == pd.Timedelta(days=1):
            cur_run += 1
        else:
            longest = max(longest, cur_run)
            cur_run = 1
    longest = max(longest, cur_run)
    # current streak (ending at last date)
    cur_streak = 1
    for i in range(len(uniq)-1, 0, -1):
        if (uniq.iloc[i] - uniq.iloc[i-1]) == pd.Timedelta(days=1):
            cur_streak += 1
        else:
            break
    return cur_streak, longest

def best_day_per_subject(df):
    res = {}
    for subj, group in df.groupby('Subject'):
        daily = group.groupby('Date')['Duration'].sum()
        best_date = daily.idxmax()
        res[subj] = (best_date, int(daily.max()))
    return res

def create_pdf_report(title, insights_text, chart_images_bytes: dict, table_df: pd.DataFrame = None):
    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()
    pdf.set_font("Arial", 'B', 16)
    pdf.cell(0, 8, title, ln=True, align='L')
    pdf.ln(4)
    pdf.set_font("Arial", size=11)
    for line in insights_text.splitlines():
        pdf.multi_cell(0, 6, line)
    pdf.ln(4)
    # charts
    for name, img_bytes in chart_images_bytes.items():
        try:
            tmp = ASSETS_DIR / f"tmp_{name}.png"
            with open(tmp, "wb") as f:
                f.write(img_bytes)
            pdf.image(str(tmp), w=180)
            pdf.ln(4)
            tmp.unlink(missing_ok=True)
        except Exception:
            continue
    # table summary (if provided)
    if table_df is not None and not table_df.empty:
        pdf.add_page()
        pdf.set_font("Arial", 'B', 12)
        pdf.cell(0, 8, "Table: Top Subjects", ln=True)
        pdf.ln(2)
        pdf.set_font("Arial", size=10)
        # print table rows (truncate to reasonable count)
        rows = table_df.head(40).reset_index()
        col_w = [80, 40]  # Subject, Minutes
        for idx, row in rows.iterrows():
            subj = str(row['Subject'])[:40]
            mins = str(int(row['Duration']))
            pdf.cell(col_w[0], 6, subj, border=0)
            pdf.cell(col_w[1], 6, mins, ln=True)
    out = io.BytesIO()
    pdf.output(out)
    return out.getvalue()

def make_download_bytes(contents: bytes, filename: str, mime: str):
    b64 = base64.b64encode(contents).decode()
    href = f"data:{mime};base64,{b64}"
    return href

def send_email_with_attachment(smtp_host, smtp_port, username, password, to_email, subject, body, attachment_bytes, attachment_name, use_ssl=True):
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = formataddr((username, username))
    msg['To'] = to_email
    msg.set_content(body)
    msg.add_attachment(attachment_bytes, maintype='application', subtype='pdf', filename=attachment_name)
    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as server:
                server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                server.ehlo()
                server.starttls()
                server.login(username, password)
                server.send_message(msg)
        return True, "Email sent successfully."
    except Exception as e:
        return False, f"Failed to send email: {e}"

# -------------------------------
# Session / Persistent settings
# -------------------------------
if 'settings' not in st.session_state:
    st.session_state['settings'] = load_persistent_settings()

# -------------------------------
# Theme CSS (full dark/light)
# -------------------------------
def set_theme_css(theme_choice):
    # More complete dark / light styling
    if theme_choice == 'dark':
        st.markdown(
            """
            <style>
            .stApp { background: linear-gradient(180deg,#061025,#0b1220); color: #e6eef6; }
            .css-18e3th9 { color: #e6eef6; }
            .stSidebar { background-color: #071126; }
            .stButton>button { background-color: #1f2937; color: #e6eef6; border-radius:8px; }
            .stDownloadButton>button { background-color: #0b6bd3; color: #fff; border-radius:8px; }
            .stMarkdown { color: #dbeafe; }
            .stDataFrameContainer { background-color: #071126; }
            </style>
            """, unsafe_allow_html=True)
    elif theme_choice == 'light':
        st.markdown(
            """
            <style>
            .stApp { background: #ffffff; color: #0f172a; }
            .stSidebar { background-color: #f8fafc; }
            .stButton>button { background-color: #e2e8f0; color: #0f172a; border-radius:8px; }
            </style>
            """, unsafe_allow_html=True)
    else:
        pass

# -------------------------------
# Top UI
# -------------------------------
st.title("📊 Smart Study Dashboard — Ultimate")
st.markdown("Track time, set/save goals, get insights, export & share reports. All features enabled.")

# Sidebar: Upload + Settings + Share
st.sidebar.title("Upload • Settings • Share")

uploaded_file = st.sidebar.file_uploader("Upload your study_data.csv", type=["csv"], help="CSV must have columns: Date, Subject, Duration, (optional Notes).")

with st.sidebar.expander("⚙️ Settings (saved to disk)", expanded=False):
    curr = st.session_state['settings']
    s_daily = st.number_input("Daily goal (minutes)", min_value=0, step=10, value=int(curr.get('daily_goal',60)))
    s_weekly = st.number_input("Weekly goal (minutes)", min_value=0, step=10, value=int(curr.get('weekly_goal',600)))
    s_monthly = st.number_input("Monthly goal (minutes)", min_value=0, step=10, value=int(curr.get('monthly_goal',2400)))
    s_theme = st.selectbox("Theme", options=['auto','light','dark'], index=['auto','light','dark'].index(curr.get('theme','auto')))
    if st.button("Save settings to disk"):
        st.session_state['settings'].update({'daily_goal':s_daily,'weekly_goal':s_weekly,'monthly_goal':s_monthly,'theme':s_theme})
        ok = save_persistent_settings(st.session_state['settings'])
        if ok:
            st.success("Settings saved to study_settings.json")
        else:
            st.error("Failed to save settings (permission issue?).")

    if st.button("Export settings JSON"):
        blob = json.dumps(st.session_state['settings'], indent=2).encode('utf-8')
        st.download_button("Download settings.json", data=blob, file_name="study_settings.json", mime="application/json")

    uploaded_settings = st.file_uploader("Import settings JSON", type=["json"], key="import_settings")
    if uploaded_settings:
        try:
            loaded = json.load(uploaded_settings)
            for k in ['daily_goal','weekly_goal','monthly_goal','theme']:
                if k not in loaded:
                    raise ValueError("Invalid settings file.")
            st.session_state['settings'].update(loaded)
            st.success("Imported settings into session.")
        except Exception as e:
            st.error(f"Failed to import settings: {e}")

set_theme_css(st.session_state['settings'].get('theme','auto'))

# Quick filter presets + compare
quick_filter = st.sidebar.radio("Quick Date Range", options=["All time","This week","Last week","This month","Last month","Custom"], index=0)
compare_mode = st.sidebar.checkbox("Compare two ranges", value=False)

if uploaded_file is None:
    st.info("Upload your `study_data.csv` to start. You can also download a sample CSV below to try.")
    # Provide sample CSV download
    sample_csv = """Date,Subject,Duration,Notes
2025-08-01,Math,120,Calculus practice
2025-08-01,History,60,WWII reading
2025-08-02,Math,90,Algebra
2025-08-03,Physics,80,Chapter 4
2025-08-04,Chemistry,50,Labs
2025-08-05,Math,110,Integration
2025-08-06,History,70,Notes review
2025-08-07,Computer Science,130,Project
"""
    st.download_button("Download sample CSV", data=sample_csv.encode('utf-8'), file_name=SAMPLE_CSV_NAME, mime="text/csv")
    st.stop()

# load and validate CSV
try:
    raw_df = pd.read_csv(uploaded_file)
    df = validate_and_prepare(raw_df)
except Exception as e:
    st.error(f"Failed to parse/validate CSV: {e}")
    st.stop()

min_date = df['Date'].min().date()
max_date = df['Date'].max().date()

# date range selection logic
if quick_filter == "All time":
    start1 = min_date; end1 = max_date
elif quick_filter == "This week":
    today = datetime.now().date()
    start1 = today - timedelta(days=today.weekday()); end1 = today
elif quick_filter == "Last week":
    today = datetime.now().date()
    start1 = today - timedelta(days=today.weekday()+7); end1 = start1 + timedelta(days=6)
elif quick_filter == "This month":
    today = datetime.now().date()
    start1 = today.replace(day=1); end1 = today
elif quick_filter == "Last month":
    today = datetime.now().date()
    first = today.replace(day=1)
    last_month_end = first - timedelta(days=1)
    start1 = last_month_end.replace(day=1); end1 = last_month_end
else:
    dr = st.sidebar.date_input("Select Date Range (Primary)", value=(min_date, max_date), min_value=min_date, max_value=max_date)
    if isinstance(dr, (tuple, list)):
        start1, end1 = dr[0], dr[1]
    else:
        start1 = dr; end1 = dr

if compare_mode:
    dr2 = st.sidebar.date_input("Compare: Range 2", value=(min_date, max_date), min_value=min_date, max_value=max_date, key="compare_range")
    if isinstance(dr2, (tuple, list)):
        start2, end2 = dr2[0], dr2[1]
    else:
        start2, end2 = dr2, dr2
else:
    start2 = end2 = None

subjects = sorted(df['Subject'].unique().tolist())
sel_subjects = st.sidebar.multiselect("Select Subjects", options=subjects, default=subjects)

# Subject icons: emoji default map + allow uploads
DEFAULT_ICON_MAP = {
    "Math": "🧮", "History": "📜", "Physics": "⚛️", "Chemistry": "⚗️",
    "Computer Science": "💻", "Biology": "🧬", "Language": "📝", "Default": "📘"
}

# Subject icons: emoji only (no uploads)
DEFAULT_ICON_MAP = {
    "Math": "🧮",
    "History": "📜",
    "Physics": "⚛️",
    "Chemistry": "⚗️",
    "Computer Science": "💻",
    "Biology": "🧬",
    "Language": "📝",
    "Default": "📘"
}

def get_subject_icon(subj):
    return DEFAULT_ICON_MAP.get(subj, DEFAULT_ICON_MAP["Default"])

# build color map (consistent)
palette = px.colors.qualitative.Plotly
color_map = {}
for i, s in enumerate(subjects):
    color_map[s] = palette[i % len(palette)]

# filtered frames
mask1 = date_range_mask(df, start1, end1) & df['Subject'].isin(sel_subjects)
df1 = df[mask1].copy()
if compare_mode:
    mask2 = date_range_mask(df, start2, end2) & df['Subject'].isin(sel_subjects)
    df2 = df[mask2].copy()
else:
    df2 = pd.DataFrame(columns=df.columns)

# Preview
st.subheader("Preview — Primary Range (sorted)")
if df1.empty:
    st.warning("No data in primary range / selected subjects.")
else:
    preview = df1.sort_values('Date').reset_index(drop=True)
    preview.index = range(1, len(preview)+1)
    st.dataframe(preview[['Date','Subject','Duration','Notes']])

# -------------------------------
# Insights & charts (primary)
# -------------------------------
st.header("Insights • Primary Range")
colA, colB = st.columns([2,1])
if df1.empty:
    colA.write("No charts to show.")
else:
    with colA:
        subj_totals = compute_subject_totals(df1)
        # bar chart with icons in labels via hover
        bar_df = subj_totals.reset_index().rename(columns={'Duration':'Minutes'})
        bar_df['icon'] = bar_df['Subject'].apply(get_subject_icon)
        fig_bar = px.bar(bar_df, x='Subject', y='Minutes', title='Study Time by Subject (Primary)', text='Minutes', color='Subject', color_discrete_map=color_map)
        fig_bar.update_traces(textposition='outside', hovertemplate="%{x}<br>%{y} minutes")
        st.plotly_chart(fig_bar, use_container_width=True)

        fig_pie = px.pie(names=subj_totals.index, values=subj_totals.values, title='Distribution by Subject (Primary)', hole=0.35)
        st.plotly_chart(fig_pie, use_container_width=True)

        weekly = df1.set_index('Date').resample('W')['Duration'].sum().rename('Minutes')
        fig_week = px.line(weekly.reset_index(), x='Date', y='Minutes', markers=True, title='Weekly Study Minutes (Primary)')
        st.plotly_chart(fig_week, use_container_width=True)

        daily = df1.groupby('Date')['Duration'].sum().rename('Minutes')
        fig_day = px.line(daily.reset_index(), x='Date', y='Minutes', markers=True, title='Daily Study Minutes (Primary)')
        st.plotly_chart(fig_day, use_container_width=True)

    with colB:
        st.subheader("Key Insights")
        subj_totals = compute_subject_totals(df1) if not df1.empty else pd.Series()
        if not subj_totals.empty:
            st.markdown("**Top subjects (3)**")
            for subj, val in list(subj_totals.items())[:3]:
                html_icon = get_subject_icon(subj)
                st.markdown(f"{html_icon} **{subj}** — {int(val)} min", unsafe_allow_html=True)

            most = subj_totals.idxmax(); least = subj_totals.idxmin()
            st.markdown(f"✅ **Most studied:** {most} ({int(subj_totals.max())} min)")
            st.markdown(f"⚠️ **Least studied:** {least} ({int(subj_totals.min())} min)")

        if not daily.empty:
            best_day = daily.idxmax()
            st.markdown(f"📅 **Most productive day:** {best_day.date()} ({int(daily.max())} min)")
        if not weekly.empty:
            best_week = weekly.idxmax()
            st.markdown(f"📈 **Best week ended:** {best_week.date()} ({int(weekly.max())} min)")

        avg_daily = daily.mean() if not daily.empty else 0
        st.markdown(f"⏱️ **Average study (per active day):** {avg_daily:.1f} min")

        cur_streak, long_streak = consecutive_day_streak(df1['Date'])
        st.markdown(f"🔥 **Current streak:** {cur_streak} days")
        st.markdown(f"🏆 **Longest streak:** {long_streak} days")

        bps = best_day_per_subject(df1)
        if bps:
            st.markdown("🎯 **Best day per subject (sample):**")
            for s,(d,m) in list(bps.items())[:5]:
                st.markdown(f"- **{s}**: {d.date()} — {m} min")

        total_week_minutes = int(weekly.sum()) if not weekly.empty else int(df1['Duration'].sum())
        goal = st.session_state['settings']['weekly_goal']
        st.markdown(f"🎯 **Weekly goal progress:** {total_week_minutes} / {goal} min")
        fig_gauge = go.Figure(go.Indicator(mode="gauge+number", value=total_week_minutes, title={'text':f"Weekly (goal {goal} min)"}, gauge={'axis': {'range':[0, max(goal, total_week_minutes*1.5)]}, 'bar':{'color':'#2563eb'}}))
        st.plotly_chart(fig_gauge, use_container_width=True)

# -------------------------------
# Compare mode
# -------------------------------
if compare_mode:
    st.header("Compare Ranges")
    col1, col2 = st.columns(2)
    col1.markdown(f"**Range 1:** {start1} → {end1}")
    col2.markdown(f"**Range 2:** {start2} → {end2}")
    t1 = int(df1['Duration'].sum())
    t2 = int(df2['Duration'].sum()) if not df2.empty else 0
    st.metric(label=f"Total minutes (Range1)", value=f"{t1} min", delta=f"{t1-t2} vs Range2")
    if not df1.empty and not df2.empty:
        # side-by-side bar
        comp_df = pd.DataFrame({
            'Subject': list(set(df1['Subject'].unique()).union(set(df2['Subject'].unique())))
        })
        comp_df['Range1'] = comp_df['Subject'].map(df1.groupby('Subject')['Duration'].sum()).fillna(0)
        comp_df['Range2'] = comp_df['Subject'].map(df2.groupby('Subject')['Duration'].sum()).fillna(0)
        comp_long = comp_df.melt(id_vars='Subject', var_name='Range', value_name='Minutes')
        fig_comp = px.bar(comp_long, x='Subject', y='Minutes', color='Range', barmode='group', title='Subject Comparison')
        st.plotly_chart(fig_comp, use_container_width=True)

# -------------------------------
# Export / PDF / Email
# -------------------------------
st.header("Export • PDF • Share")

# Download filtered CSV
csv_bytes = df1.to_csv(index=False).encode('utf-8')
st.download_button("Download filtered CSV (Primary)", data=csv_bytes, file_name="study_report_primary.csv", mime="text/csv")

# create chart images (kaleido optional)
chart_images = {}
try:
    if 'fig_bar' in locals():
        chart_images['bar'] = fig_bar.to_image(format='png', engine='kaleido', width=900, height=450)
    if 'fig_pie' in locals():
        chart_images['pie'] = fig_pie.to_image(format='png', engine='kaleido', width=700, height=400)
    if 'fig_week' in locals():
        chart_images['week'] = fig_week.to_image(format='png', engine='kaleido', width=900, height=400)
    if 'fig_day' in locals():
        chart_images['day'] = fig_day.to_image(format='png', engine='kaleido', width=900, height=400)
except Exception:
    chart_images = {}

insights_lines = [
    f"Primary Range: {start1} -> {end1}",
    f"Subjects: {', '.join(sel_subjects)}",
    ""
]
if not df1.empty:
    insights_lines.append(f"Total minutes (primary): {int(df1['Duration'].sum())}")
    top = compute_subject_totals(df1)
    if not top.empty:
        insights_lines.append(f"Top subject: {top.idxmax()} ({int(top.max())} min)")
    if not df1.empty:
        daily = df1.groupby('Date')['Duration'].sum()
        insights_lines.append(f"Most productive day: {daily.idxmax().date()} ({int(daily.max())} min)")
    cur_streak, long_streak = consecutive_day_streak(df1['Date'])
    insights_lines.append(f"Current streak: {cur_streak} days")
    insights_lines.append(f"Longest streak: {long_streak} days")
else:
    insights_lines.append("No data in primary range.")
insights_text = "\n".join(insights_lines)

if st.button("Generate PDF report (Primary)"):
    top_table = compute_subject_totals(df1).reset_index().rename(columns={'Duration':'Minutes'})
    pdf_bytes = create_pdf_report("Smart Study Dashboard — Report", insights_text, chart_images, table_df=top_table)
    st.session_state['last_report'] = pdf_bytes
    st.success("PDF generated. Use the download button below or share via email.")
    st.download_button("Download PDF report", data=pdf_bytes, file_name="study_report_primary.pdf", mime="application/pdf")

# Email / Share
with st.expander("📤 Share report via email (SMTP)", expanded=False):
    st.markdown("Provide SMTP details and recipient. The app will send the generated PDF as attachment. Credentials are used only for sending (not stored, unless you choose to save settings to disk). Use App Passwords when possible.")
    smtp_host = st.text_input("SMTP host (e.g. smtp.gmail.com)", value="smtp.gmail.com")
    smtp_port = st.number_input("SMTP port", min_value=1, max_value=65535, value=465)
    use_ssl = st.checkbox("Use SSL (recommended)", value=True)
    smtp_user = st.text_input("SMTP username (email)")
    smtp_pwd = st.text_input("SMTP password / app password", type="password")
    recipient = st.text_input("Recipient email (to)")
    email_subject = st.text_input("Email subject", value="Study Dashboard Report")
    email_body = st.text_area("Email body", value="Attached: Smart Study Dashboard report (PDF).")
    send_and_save = st.checkbox("Save SMTP & recipient to settings file (encrypted? no — plain JSON). Only check if you trust this environment.", value=False)
    if st.button("Send report via email"):
        if 'last_report' not in st.session_state:
            st.error("Generate PDF first (click 'Generate PDF report (Primary)') before sending.")
        elif not smtp_user or not smtp_pwd or not recipient:
            st.error("Provide SMTP username, password, and recipient.")
        else:
            ok, msg = send_email_with_attachment(smtp_host, smtp_port, smtp_user, smtp_pwd, recipient, email_subject, email_body, st.session_state['last_report'], "study_report_primary.pdf", use_ssl=use_ssl)
            if ok:
                st.success(msg)
                if send_and_save:
                    st.session_state['settings']['saved_email'] = {"smtp_host": smtp_host, "smtp_port": smtp_port, "use_ssl": use_ssl, "smtp_user": smtp_user, "recipient": recipient}
                    save_persistent_settings(st.session_state['settings'])
                    st.success("Saved SMTP/recipient to settings file (study_settings.json). Be careful with credentials.")
            else:
                st.error(msg)

# Extra visuals
st.header("Extra breakdown")
if not df1.empty:
    c1, c2, c3 = st.columns(3)
    c1.metric("Top Subject", compute_subject_totals(df1).index[0], f"{int(compute_subject_totals(df1).iloc[0])} min")
    c2.metric("Active days", value=str(df1['Date'].nunique()))
    c3.metric("Sessions", value=str(len(df1)))

st.markdown("---")
st.markdown("**Notes**: To run locally: `streamlit run app.py`. PDF uses `fpdf`. Chart PNG export requires `kaleido` with Plotly for best results. SMTP sends directly from your app — use app-specific passwords for Gmail and be careful with credentials.")
