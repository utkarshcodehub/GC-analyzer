import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from wordcloud import WordCloud
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')
import re
import unicodedata
from fpdf import FPDF
import tempfile
import os

st.set_page_config(page_title="GC Analyzer", layout="wide", page_icon="💬")

st.markdown("""
<style>
    .stApp { background-color: #0f1117; }
    [data-testid="metric-container"] {
        background: #1a1d27; border: 1px solid #2a2d3e;
        border-radius: 12px; padding: 16px;
    }
    [data-testid="metric-container"] label { color: #8b8fa8 !important; font-size: 13px !important; }
    [data-testid="metric-container"] [data-testid="metric-value"] {
        color: #e2e8f0 !important; font-size: 28px !important; font-weight: 700 !important;
    }
    h2, h3 { color: #e2e8f0 !important; }
    [data-testid="stFileUploader"] {
        background: #1a1d27; border: 1px dashed #3a3d5e; border-radius: 12px; padding: 8px;
    }
    hr { border-color: #2a2d3e !important; }
    #MainMenu, footer { visibility: hidden; }
    .profile-card {
        background: #1a1d27; border: 1px solid #2a2d3e; border-radius: 16px;
        padding: 1.5rem; margin-bottom: 1rem;
    }
    .stat-pill {
        display: inline-block; background: #0f1117;
        border: 1px solid #2a2d3e; border-radius: 20px;
        padding: 4px 12px; margin: 4px; font-size: 12px; color: #8b8fa8;
    }
    .ignored-msg {
        background: #1a1d27; border-left: 3px solid #FF6584;
        border-radius: 8px; padding: 1rem; margin: 0.5rem 0;
    }
</style>
""", unsafe_allow_html=True)

PLOT_TEMPLATE = "plotly_dark"
PLOT_BG = "#1a1d27"
PAPER_BG = "#1a1d27"
ACCENT_COLORS = ["#6C63FF", "#FF6584", "#43D9AD", "#FFB347", "#4FC3F7", "#F06292"]


def strip_emojis(text):
    """Remove emojis and characters unsupported by standard PDF fonts."""
    if not isinstance(text, str):
        text = str(text)
    cleaned = []
    for c in text:
        cat = unicodedata.category(c)
        # Remove: So=Symbol Other, Cs=Surrogate, Co=Private Use, Cn=Unassigned
        if cat in ('So', 'Cs', 'Co', 'Cn'):
            continue
        # Remove anything above basic multilingual plane
        if ord(c) > 65535:
            continue
        cleaned.append(c)
    return ''.join(cleaned)


def styled_fig(fig, height=380):
    fig.update_layout(
        template=PLOT_TEMPLATE, paper_bgcolor=PAPER_BG, plot_bgcolor=PLOT_BG,
        height=height, font=dict(family="Inter, sans-serif", size=13, color="#c9d1d9"),
        margin=dict(t=40, b=40, l=20, r=20),
        xaxis=dict(gridcolor="#2a2d3e", linecolor="#2a2d3e"),
        yaxis=dict(gridcolor="#2a2d3e", linecolor="#2a2d3e"),
    )
    return fig


def parse_whatsapp(file):
    lines = [line.decode('utf-8').replace('\u200e', '').replace('\u202f', ' ').strip() for line in file]

    patterns = [
        r'\[(\d{1,2}/\d{1,2}/\d{2,4}), (\d{1,2}:\d{2}:\d{2} ?(?:AM|PM|am|pm))\] ([^:]+): (.*)',
        r'\[(\d{1,2}/\d{1,2}/\d{2,4}), (\d{1,2}:\d{2}:\d{2})\] ([^:]+): (.*)',
        r'(\d{1,2}/\d{1,2}/\d{2,4}), (\d{1,2}:\d{2} ?(?:AM|PM|am|pm)) - ([^:]+): (.*)',
        r'(\d{1,2}/\d{1,2}/\d{2,4}), (\d{1,2}:\d{2}:\d{2}) - ([^:]+): (.*)',
    ]

    dt_formats = [
        ['%d/%m/%y %I:%M:%S %p', '%m/%d/%y %I:%M:%S %p', '%d/%m/%Y %I:%M:%S %p'],
        ['%d/%m/%y %H:%M:%S', '%m/%d/%y %H:%M:%S', '%d/%m/%Y %H:%M:%S'],
        ['%d/%m/%y %I:%M %p', '%m/%d/%y %I:%M %p', '%d/%m/%Y %I:%M %p'],
        ['%d/%m/%y %H:%M:%S', '%m/%d/%y %H:%M:%S', '%d/%m/%Y %H:%M:%S'],
    ]

    matched_pattern = None
    for i, pat in enumerate(patterns):
        for line in lines[:20]:
            if re.match(pat, line):
                matched_pattern = (i, pat)
                break
        if matched_pattern:
            break

    if not matched_pattern:
        return pd.DataFrame()

    pat_idx, pat = matched_pattern
    messages = []
    for line in lines:
        match = re.match(pat, line)
        if match:
            date, time, sender, message = match.groups()
            messages.append({'date': date, 'time': time.strip(), 'sender': sender.strip(), 'message': message})

    if not messages:
        return pd.DataFrame()

    df = pd.DataFrame(messages)

    parsed = False
    for fmt in dt_formats[pat_idx]:
        try:
            df['datetime'] = pd.to_datetime(df['date'] + ' ' + df['time'], format=fmt)
            parsed = True
            break
        except:
            continue

    if not parsed:
        try:
            df['datetime'] = pd.to_datetime(df['date'] + ' ' + df['time'], dayfirst=True)
        except:
            return pd.DataFrame()

    df['hour'] = df['datetime'].dt.hour
    df['day_of_week'] = df['datetime'].dt.day_name()
    df['month'] = df['datetime'].dt.strftime('%b %Y')
    return df


def compute_stats(df):
    stats = {}
    df_s = df.sort_values('datetime').reset_index(drop=True)
    df_s['gap_mins'] = df_s['datetime'].diff().dt.total_seconds() / 60
    df_s['prev_sender'] = df_s['sender'].shift(1)

    # Ghost score
    ghost = {}
    for name in df['sender'].unique():
        their_msgs = df_s[df_s['sender'] == name].index
        killed = sum(1 for i in their_msgs if i + 1 < len(df_s) and df_s.loc[i + 1, 'gap_mins'] > 30)
        ghost[name] = round((killed / max(len(their_msgs), 1)) * 100, 1)
    stats['ghost'] = pd.Series(ghost).sort_values(ascending=False)

    # Conversation killers
    killers = df_s[df_s['gap_mins'].shift(-1) > 120]['sender'].value_counts()
    stats['killers'] = killers

    # Most ignored messages
    df_s['next_gap'] = df_s['gap_mins'].shift(-1)
    ignored = df_s[df_s['next_gap'] > 60][['datetime', 'sender', 'message', 'next_gap']].copy()
    ignored = ignored[~ignored['message'].str.contains('omitted|http|https', case=False, na=False)]
    ignored = ignored.sort_values('next_gap', ascending=False).head(5)
    stats['ignored'] = ignored

    # Reply speed
    reply_speed = {}
    for name in df['sender'].unique():
        their_replies = df_s[(df_s['sender'] == name) & (df_s['prev_sender'] != name)]
        avg = their_replies['gap_mins'].median()
        reply_speed[name] = round(avg, 1) if pd.notna(avg) else 0
    stats['reply_speed'] = pd.Series(reply_speed).sort_values()

    # Conversation starters
    starters = df_s[df_s['gap_mins'] > 120]['sender'].value_counts()
    stats['starters'] = starters

    return df_s, stats


def generate_pdf_report(df, stats, start_date, end_date):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(108, 99, 255)
    pdf.cell(0, 12, "WhatsApp Group Analyzer Report", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(139, 143, 168)
    pdf.cell(0, 6, f"Period: {start_date} to {end_date}", ln=True)
    pdf.cell(0, 6, f"Generated on {pd.Timestamp.now().strftime('%d %b %Y, %H:%M')}", ln=True)
    pdf.ln(6)

    pdf.set_draw_color(42, 45, 62)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(6)

    # Summary
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(226, 232, 240)
    pdf.cell(0, 8, "Group Summary", ln=True)
    pdf.ln(2)

    summary = [
        ("Total Messages", f"{len(df):,}"),
        ("Members", str(df['sender'].nunique())),
        ("Days Active", str(df['datetime'].dt.date.nunique())),
        ("Most Active Member", strip_emojis(df['sender'].value_counts().idxmax())),
        ("Biggest Ghost", strip_emojis(stats['ghost'].idxmax())),
        ("Top Conversation Killer", strip_emojis(stats['killers'].idxmax()) if len(stats['killers']) else "-"),
    ]
    pdf.set_font("Helvetica", "", 11)
    for label, value in summary:
        pdf.set_text_color(139, 143, 168)
        pdf.cell(70, 7, label + ":", ln=False)
        pdf.set_text_color(226, 232, 240)
        pdf.cell(0, 7, value, ln=True)
    pdf.ln(6)

    # Per member table
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(226, 232, 240)
    pdf.cell(0, 8, "Per Member Breakdown", ln=True)
    pdf.ln(2)

    pdf.set_fill_color(26, 29, 39)
    pdf.set_text_color(108, 99, 255)
    pdf.set_font("Helvetica", "B", 9)
    cols = ["Member", "Messages", "Ghost %", "Kills", "Starts", "Reply (min)", "Vocab"]
    widths = [45, 22, 20, 18, 18, 25, 22]
    for col, w in zip(cols, widths):
        pdf.cell(w, 8, col, border=0, fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", "", 9)
    for i, name in enumerate(df['sender'].value_counts().index):
        fill = i % 2 == 0
        if fill:
            pdf.set_fill_color(26, 29, 39)
        else:
            pdf.set_fill_color(15, 17, 23)
        pdf.set_text_color(226, 232, 240)
        vocab = int(df[df['sender'] == name]['message'].str.split().explode().nunique())
        row = [
            strip_emojis(name)[:22],
            str(int(df[df['sender'] == name].shape[0])),
            f"{stats['ghost'].get(name, 0)}%",
            str(int(stats['killers'].get(name, 0))),
            str(int(stats['starters'].get(name, 0))),
            f"{stats['reply_speed'].get(name, 0)} min",
            str(vocab)
        ]
        for val, w in zip(row, widths):
            pdf.cell(w, 7, val, border=0, fill=True)
        pdf.ln()

    pdf.ln(6)

    # Most ignored messages
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(226, 232, 240)
    pdf.cell(0, 8, "Most Ignored Messages", ln=True)
    pdf.ln(2)
    pdf.set_font("Helvetica", "", 9)
    for _, row in stats['ignored'].iterrows():
        silence_hrs = round(row['next_gap'] / 60, 1)
        pdf.set_text_color(139, 143, 168)
        sender_clean = strip_emojis(row['sender'])
        pdf.cell(0, 6, f"{sender_clean}  -  {row['datetime'].strftime('%d %b %Y, %H:%M')}  -  Ignored for {silence_hrs} hrs", ln=True)
        pdf.set_text_color(226, 232, 240)
        msg_clean = strip_emojis(row['message'][:120] + ('...' if len(row['message']) > 120 else ''))
        pdf.multi_cell(0, 6, msg_clean)
        pdf.ln(2)

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
    pdf.output(tmp.name)
    return tmp.name


# ── Header ───────────────────────────────────────────────────────────────────
st.markdown("""
<div style='padding: 2rem 0 1rem 0;'>
    <h1 style='color: #e2e8f0; font-size: 2rem; font-weight: 800; margin: 0;'>
        💬 GC Analyzer
    </h1>
    <p style='color: #8b8fa8; margin-top: 0.4rem; font-size: 1rem;'>
        Upload any group chat export and uncover the real dynamics.
    </p>
</div>
""", unsafe_allow_html=True)

uploaded_file = st.file_uploader("Upload your WhatsApp chat export (.txt)", type="txt")

if not uploaded_file:
    st.markdown("""
    <div style='background:#1a1d27; border:1px solid #2a2d3e; border-radius:12px; padding:1.5rem; margin-top:1rem; color:#8b8fa8;'>
        <b style='color:#e2e8f0'>How to export your chat:</b><br><br>
        WhatsApp → Open group → ⋮ Menu → More → Export Chat → Without Media → Save the .txt file
    </div>
    """, unsafe_allow_html=True)
    st.stop()

df_raw = parse_whatsapp(uploaded_file)

if df_raw.empty:
    st.error("Couldn't parse this file. Make sure it's a WhatsApp chat export (.txt) exported without media.")
    st.stop()

real_members = df_raw['sender'].value_counts()
real_members = real_members[real_members >= 10].index
df_raw = df_raw[df_raw['sender'].isin(real_members)]

# ── Date range filter ─────────────────────────────────────────────────────────
st.markdown("### 📅 Filter by date range")
min_date = df_raw['datetime'].dt.date.min()
max_date = df_raw['datetime'].dt.date.max()
col_d1, col_d2 = st.columns(2)
start_date = col_d1.date_input("From", min_date, min_value=min_date, max_value=max_date)
end_date = col_d2.date_input("To", max_date, min_value=min_date, max_value=max_date)
df = df_raw[(df_raw['datetime'].dt.date >= start_date) & (df_raw['datetime'].dt.date <= end_date)]

if df.empty:
    st.warning("No messages in this date range.")
    st.stop()

df_sorted, stats = compute_stats(df)

st.success(f"Showing **{len(df):,} messages** · **{df['sender'].nunique()} members** · {start_date} → {end_date}")
st.divider()

# ── Metrics ───────────────────────────────────────────────────────────────────
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Messages", f"{len(df):,}")
c2.metric("Most Active", strip_emojis(df['sender'].value_counts().idxmax()))
c3.metric("Biggest Ghost", strip_emojis(stats['ghost'].idxmax()))
c4.metric("Top Killer", strip_emojis(stats['killers'].idxmax()) if len(stats['killers']) else "—")
st.divider()

# ── PDF Export ────────────────────────────────────────────────────────────────
st.markdown("### 📄 Export Report")
if st.button("Generate PDF Report"):
    with st.spinner("Building your report..."):
        pdf_path = generate_pdf_report(df, stats, start_date, end_date)
        with open(pdf_path, 'rb') as f:
            pdf_bytes = f.read()
        os.unlink(pdf_path)
    st.download_button(
        label="⬇️ Download PDF",
        data=pdf_bytes,
        file_name=f"whatsapp_report_{start_date}_{end_date}.pdf",
        mime="application/pdf"
    )

st.divider()

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["📊 Overview", "🔍 Deep Stats", "👤 Member Profiles"])

# ═══════════════════════════════════════════════
# TAB 1 — Overview
# ═══════════════════════════════════════════════
with tab1:
    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("Who talks the most?")
        counts = df['sender'].value_counts().reset_index()
        counts.columns = ['sender', 'count']
        fig = px.bar(counts, x='sender', y='count', color='sender',
                     color_discrete_sequence=ACCENT_COLORS, text='count')
        fig.update_traces(textposition='outside', marker_line_width=0)
        fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Messages")
        st.plotly_chart(styled_fig(fig), use_container_width=True)

    with col_b:
        st.subheader("Activity over time")
        monthly = df.groupby(['month', 'sender']).size().reset_index(name='count')
        monthly['month_dt'] = pd.to_datetime(monthly['month'], format='%b %Y')
        monthly = monthly.sort_values('month_dt')
        fig = px.line(monthly, x='month', y='count', color='sender',
                      color_discrete_sequence=ACCENT_COLORS, markers=True)
        fig.update_layout(xaxis_title="", yaxis_title="Messages", legend_title="")
        st.plotly_chart(styled_fig(fig), use_container_width=True)

    st.subheader("When is each person online?")
    hour_sender = df.groupby(['sender', 'hour']).size().reset_index(name='count')
    fig = px.density_heatmap(hour_sender, x='hour', y='sender', z='count',
                              color_continuous_scale='Viridis', nbinsx=24)
    fig.update_xaxes(tickvals=list(range(0, 24)))
    fig.update_layout(xaxis_title="Hour of Day", yaxis_title="")
    st.plotly_chart(styled_fig(fig, height=320), use_container_width=True)

    st.subheader("What does each person talk about?")
    top_senders = df['sender'].value_counts().head(3).index
    wc_cols = st.columns(len(top_senders))
    STOPWORDS = {'Media', 'omitted', 'message', 'deleted', 'http', 'https', 'www', 'null', 'image'}
    for i, name in enumerate(top_senders):
        text = ' '.join(df[df['sender'] == name]['message'].tolist())
        if len(text.strip()) > 50:
            wc = WordCloud(width=600, height=350, background_color='#1a1d27',
                           colormap='cool', stopwords=STOPWORDS, max_words=60).generate(text)
            fig_wc, ax = plt.subplots(figsize=(5, 3))
            fig_wc.patch.set_facecolor('#1a1d27')
            ax.set_facecolor('#1a1d27')
            ax.imshow(wc, interpolation='bilinear')
            ax.axis('off')
            ax.set_title(strip_emojis(name), color='#e2e8f0', fontsize=12, fontweight='bold')
            wc_cols[i].pyplot(fig_wc)
            plt.close()

# ═══════════════════════════════════════════════
# TAB 2 — Deep Stats
# ═══════════════════════════════════════════════
with tab2:
    col_e, col_f = st.columns(2)

    with col_e:
        st.subheader("👻 Ghost Score")
        st.caption("% of their messages after which the group went quiet (>30 min)")
        ghost_df = stats['ghost'].reset_index()
        ghost_df.columns = ['sender', 'ghost_score']
        fig = px.bar(ghost_df, x='ghost_score', y='sender', orientation='h',
                     color='ghost_score', color_continuous_scale='Reds', text='ghost_score')
        fig.update_traces(texttemplate='%{text}%', textposition='outside')
        fig.update_layout(showlegend=False, xaxis_title="Ghost %", yaxis_title="",
                          coloraxis_showscale=False)
        st.plotly_chart(styled_fig(fig, height=320), use_container_width=True)

    with col_f:
        st.subheader("💀 Conversation Killers")
        st.caption("Who sends the last message before a 2hr silence")
        killers_df = stats['killers'].reset_index()
        killers_df.columns = ['sender', 'count']
        fig = px.bar(killers_df, x='count', y='sender', orientation='h',
                     color='sender', color_discrete_sequence=ACCENT_COLORS, text='count')
        fig.update_traces(textposition='outside', marker_line_width=0)
        fig.update_layout(showlegend=False, xaxis_title="Times", yaxis_title="")
        st.plotly_chart(styled_fig(fig, height=320), use_container_width=True)

    col_g, col_h = st.columns(2)

    with col_g:
        st.subheader("⚡ Median Reply Speed")
        st.caption("Lower = responds faster")
        speed_df = stats['reply_speed'].reset_index()
        speed_df.columns = ['sender', 'minutes']
        fig = px.bar(speed_df, x='sender', y='minutes', color='sender',
                     color_discrete_sequence=ACCENT_COLORS, text='minutes')
        fig.update_traces(texttemplate='%{text} min', textposition='outside')
        fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Minutes")
        st.plotly_chart(styled_fig(fig), use_container_width=True)

    with col_h:
        st.subheader("🔁 Who replies to whom?")
        df_sorted['prev_sender'] = df_sorted['sender'].shift(1)
        pairs = df_sorted[df_sorted['sender'] != df_sorted['prev_sender']]
        matrix = pairs.groupby(['prev_sender', 'sender']).size().reset_index(name='count')
        pivot = matrix.pivot(index='prev_sender', columns='sender', values='count').fillna(0)
        fig = go.Figure(data=go.Heatmap(
            z=pivot.values, x=pivot.columns.tolist(), y=pivot.index.tolist(),
            colorscale='Blues', text=pivot.values.astype(int),
            texttemplate="%{text}",
            hovertemplate="From: %{y}<br>To: %{x}<br>Count: %{z}<extra></extra>"
        ))
        fig.update_layout(xaxis_title="Replied to by →", yaxis_title="Message from ↓")
        st.plotly_chart(styled_fig(fig), use_container_width=True)

    st.subheader("🙈 Most Ignored Messages")
    st.caption("Messages followed by the longest silence")
    for _, row in stats['ignored'].iterrows():
        silence_hrs = round(row['next_gap'] / 60, 1)
        st.markdown(f"""
        <div class='ignored-msg'>
            <span style='color:#8b8fa8; font-size:12px'>{row['sender']} · {row['datetime'].strftime('%d %b %Y, %H:%M')}</span><br>
            <span style='color:#e2e8f0; font-size:15px'>{row['message'][:200]}</span><br>
            <span style='color:#FF6584; font-size:12px; margin-top:4px; display:block'>😶 Ignored for {silence_hrs} hours</span>
        </div>
        """, unsafe_allow_html=True)

# ═══════════════════════════════════════════════
# TAB 3 — Member Profiles
# ═══════════════════════════════════════════════
with tab3:
    st.subheader("👤 Member Profiles")
    selected = st.selectbox("Select a member", df['sender'].unique())
    member_df = df[df['sender'] == selected]

    vocab_size = member_df['message'].str.split().explode().nunique()
    kill_count = stats['killers'].get(selected, 0)
    start_count = stats['starters'].get(selected, 0)
    ghost_pct = stats['ghost'].get(selected, 0)
    reply_med = stats['reply_speed'].get(selected, 0)
    total = len(member_df)
    pct = round(total / len(df) * 100, 1)

    st.markdown(f"""
    <div class='profile-card'>
        <h2 style='color:#e2e8f0; margin:0 0 1rem 0'>{selected}</h2>
        <div>
            <span class='stat-pill'>💬 {total:,} messages ({pct}% of group)</span>
            <span class='stat-pill'>👻 Ghost score: {ghost_pct}%</span>
            <span class='stat-pill'>💀 Conversations killed: {kill_count}</span>
            <span class='stat-pill'>🔄 Conversations started: {start_count}</span>
            <span class='stat-pill'>⚡ Avg reply: {reply_med} min</span>
            <span class='stat-pill'>📚 Vocab size: {vocab_size} words</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    col_p1, col_p2 = st.columns(2)

    with col_p1:
        st.subheader("Activity by hour")
        hour_data = member_df['hour'].value_counts().sort_index().reset_index()
        hour_data.columns = ['hour', 'count']
        fig = px.bar(hour_data, x='hour', y='count', color='count',
                     color_continuous_scale='Purples')
        fig.update_layout(showlegend=False, xaxis_title="Hour", yaxis_title="Messages",
                          coloraxis_showscale=False)
        st.plotly_chart(styled_fig(fig, height=300), use_container_width=True)

    with col_p2:
        st.subheader("Activity by day of week")
        day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        day_data = member_df['day_of_week'].value_counts().reindex(day_order, fill_value=0).reset_index()
        day_data.columns = ['day', 'count']
        fig = px.bar(day_data, x='day', y='count', color='count',
                     color_continuous_scale='Teal')
        fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="Messages",
                          coloraxis_showscale=False)
        st.plotly_chart(styled_fig(fig, height=300), use_container_width=True)

    st.subheader(f"What {strip_emojis(selected)} talks about")
    text = ' '.join(member_df['message'].tolist())
    STOPWORDS = {'Media', 'omitted', 'message', 'deleted', 'http', 'https', 'www', 'null', 'image'}
    if len(text.strip()) > 50:
        wc = WordCloud(width=900, height=400, background_color='#1a1d27',
                       colormap='plasma', stopwords=STOPWORDS, max_words=80).generate(text)
        fig_wc, ax = plt.subplots(figsize=(10, 4))
        fig_wc.patch.set_facecolor('#1a1d27')
        ax.set_facecolor('#1a1d27')
        ax.imshow(wc, interpolation='bilinear')
        ax.axis('off')
        st.pyplot(fig_wc)
        plt.close()