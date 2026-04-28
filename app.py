import streamlit as st
import pandas as pd
import time
from datetime import datetime
import io
import os
from pathlib import Path
from dotenv import load_dotenv
import plotly.express as px
import plotly.graph_objects as go

# Force reload of .env variables on every Streamlit run
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

# Import backend logic from main.py
from main import analyze_downtime, generate_llm_summary, build_html_report, send_email

# Configure Streamlit page - MUST BE FIRST STREAMLIT COMMAND
st.set_page_config(
    page_title="Plant Intelligence HQ",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Premium CSS for an Enterprise Dashboard Look
st.markdown("""
<style>
    /* Global App Background */
    .stApp {
        background-color: #f8fafc;
        color: #0f172a;
    }
    
    /* Header Styling */
    .dashboard-title {
        font-size: 2.5rem;
        font-weight: 800;
        background: linear-gradient(90deg, #1e3a8a, #3b82f6);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0px;
        padding-bottom: 0px;
    }
    
    .dashboard-subtitle {
        font-size: 1.1rem;
        color: #64748b;
        margin-bottom: 30px;
        font-weight: 400;
    }

    /* Metric Cards Glassmorphism */
    div[data-testid="stMetricValue"] {
        font-size: 2.2rem !important;
        font-weight: 700 !important;
        color: #1e293b !important;
    }
    div[data-testid="stMetricLabel"] {
        font-size: 1rem !important;
        font-weight: 600 !important;
        color: #475569 !important;
    }
    
    /* Custom Styling for specific metric cards */
    .premium-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 32px 24px;
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.05);
        transition: all 0.3s ease;
    }
    .premium-card:hover {
        transform: translateY(-8px);
        box-shadow: 0 12px 30px rgba(0, 0, 0, 0.1);
        border-color: #3b82f6;
    }
    
    /* Upload Box overrides */
    .css-1n76uvr {
        border-radius: 12px !important;
    }
    
    /* Button overrides */
    .stButton>button {
        width: 100%;
        border-radius: 8px;
        font-weight: 600;
        height: 3rem;
        transition: all 0.3s;
    }
    .stButton>button[data-baseweb="button"] {
        background: linear-gradient(90deg, #2b6cb0, #4299e1);
        border: none;
        color: white;
    }
    .stButton>button[data-baseweb="button"]:hover {
        background: linear-gradient(90deg, #2c5282, #3182ce);
        transform: scale(1.02);
    }
    
    /* Expander styling */
    .streamlit-expanderHeader {
        background-color: #f1f5f9 !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        color: #1e293b !important;
    }
</style>
""", unsafe_allow_html=True)

# ----------------- UI STRUCTURE -----------------

st.markdown('<div class="dashboard-title">🏭 Plant Intelligence HQ</div>', unsafe_allow_html=True)
st.markdown('<div class="dashboard-subtitle">Executive Analytics & Automated Reporting Engine</div>', unsafe_allow_html=True)

# Sidebar for controls
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/2830/2830180.png", width=60)
    st.markdown("## Control Center")
    st.markdown("Upload shift data to begin pipeline execution.")
    
    uploaded_files = st.file_uploader(
        "Drop Shift Data (CSV/Excel)", 
        type=["csv", "xlsx", "xls"], 
        accept_multiple_files=True
    )
    
    st.markdown("---")
    st.markdown("### System Status")
    
    llm_provider = os.getenv("LLM_PROVIDER", "openrouter").upper()
    st.success(f"🧠 AI Engine: {llm_provider}")
    
    if os.getenv("SMTP_USER") and "your-" not in os.getenv("SMTP_USER"):
        st.success("📧 SMTP: Connected")
    else:
        st.warning("📧 SMTP: Not Configured (Local Save Only)")

# Main Application Logic
if not uploaded_files:
    # Interactive Empty State
    st.markdown("<br><br>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.markdown("""
        <div class="premium-card" style="text-align:center;">
            <div style="font-size: 4rem; margin-bottom: 1rem;">📥</div>
            <h3 style="color:#1e3a8a; margin-bottom: 1rem;">1. Upload Data</h3>
            <p style="color:#475569; font-size: 1rem; line-height: 1.5;">Drop your daily Shift CSV or Excel files in the sidebar to begin analysis.</p>
        </div>
        """, unsafe_allow_html=True)
        
    with col2:
        st.markdown("""
        <div class="premium-card" style="text-align:center;">
            <div style="font-size: 4rem; margin-bottom: 1rem;">🤖</div>
            <h3 style="color:#1e3a8a; margin-bottom: 1rem;">2. AI Analysis</h3>
            <p style="color:#475569; font-size: 1rem; line-height: 1.5;">The engine will aggregate downtime and generate an executive summary.</p>
        </div>
        """, unsafe_allow_html=True)
        
    with col3:
        st.markdown("""
        <div class="premium-card" style="text-align:center;">
            <div style="font-size: 4rem; margin-bottom: 1rem;">📧</div>
            <h3 style="color:#1e3a8a; margin-bottom: 1rem;">3. Dispatch</h3>
            <p style="color:#475569; font-size: 1rem; line-height: 1.5;">A professional HTML report is instantly emailed to management.</p>
        </div>
        """, unsafe_allow_html=True)
        
    st.markdown("<br><hr><br>", unsafe_allow_html=True)
    
    st.info("💡 **Pro Tip:** Need a sample file to test the system? Download the template below.")
    sample_csv = "machine_id,downtime_minutes,date\nCNC-101,45,2026-04-29\nWELD-202,15,2026-04-29\nPRESS-303,80,2026-04-29\n"
    st.download_button(
        label="📄 Download Sample CSV Template",
        data=sample_csv,
        file_name="sample_shift_data.csv",
        mime="text/csv"
    )
else:
    # 1. DATA INGESTION & CLEANING
    frames = []
    with st.spinner("Ingesting and normalizing data..."):
        for file in uploaded_files:
            try:
                if file.name.endswith(('.csv', '.txt')):
                    file.seek(0)
                    try:
                        df = pd.read_csv(file)
                    except Exception:
                        file.seek(0)
                        df = pd.read_csv(file, sep=None, engine='python')
                else:
                    df = pd.read_excel(file)
                    
                first_col = str(df.columns[0]).lower()
                if "," in first_col and ("machine_id" in first_col or "achine_id" in first_col):
                    col_name = df.columns[0]
                    df = df[col_name].astype(str).str.split(',', expand=True)
                    df.columns = [c.strip() for c in col_name.split(',')]
                    
                df['source_file'] = file.name
                frames.append(df)
            except Exception as e:
                st.error(f"Error reading {file.name}: {e}")
                
    if frames:
        combined_df = pd.concat(frames, ignore_index=True)
        combined_df.columns = combined_df.columns.str.strip().str.lower().str.replace(" ", "_")
        
        if "achine_id" in combined_df.columns:
            combined_df.rename(columns={"achine_id": "machine_id"}, inplace=True)
            
        if "machine_id" not in combined_df.columns:
            st.error(f"⚠️ Missing 'machine_id' column. Found: {list(combined_df.columns)}")
            st.stop()
            
        if "downtime_minutes" not in combined_df.columns:
            combined_df["downtime_minutes"] = 0
            
        combined_df["downtime_minutes"] = pd.to_numeric(
            combined_df["downtime_minutes"], errors="coerce"
        ).fillna(0).astype(int)
        
        if "date" not in combined_df.columns:
            combined_df["date"] = datetime.today()
        combined_df["date"] = pd.to_datetime(combined_df["date"], errors="coerce")

        # 2. RUN ANALYSIS
        summary = analyze_downtime(combined_df)
        
        # 3. TOP METRICS ROW
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric(label="Total Machines", value=summary['total_machines'])
        with col2:
            st.metric(label="Critical Failures", value=summary['critical_count'], delta="> 30 min", delta_color="inverse")
        with col3:
            st.metric(label="Total Downtime", value=f"{summary['total_downtime_minutes']} min")
        with col4:
            st.metric(label="Most Critical", value=summary['top_downtime']['machine_id'], delta=f"{summary['top_downtime']['minutes']} min", delta_color="inverse")
            
        st.markdown("<br>", unsafe_allow_html=True)
        
        # 4. VISUALIZATIONS (PLOTLY)
        chart_col1, chart_col2 = st.columns([2, 1])
        
        with chart_col1:
            # Bar Chart
            st.markdown("#### 📉 Machine Downtime Breakdown")
            df_plot = pd.DataFrame(summary['machine_breakdown'])
            
            # Highlight critical machines in red
            threshold = summary['downtime_threshold']
            df_plot['Status'] = df_plot['total_downtime'].apply(lambda x: 'Critical' if x > threshold else 'Normal')
            color_map = {'Critical': '#e53e3e', 'Normal': '#3182ce'}
            
            fig_bar = px.bar(
                df_plot, 
                x='machine_id', 
                y='total_downtime',
                color='Status',
                color_discrete_map=color_map,
                text='total_downtime'
            )
            fig_bar.update_traces(textposition='outside')
            fig_bar.update_layout(
                plot_bgcolor='rgba(0,0,0,0)', 
                paper_bgcolor='rgba(0,0,0,0)',
                margin=dict(l=0, r=0, t=20, b=0),
                xaxis_title="",
                yaxis_title="Minutes",
                dragmode=False  # Disable panning/zooming
            )
            st.plotly_chart(fig_bar, use_container_width=True, config={'displayModeBar': False})
            
        with chart_col2:
            # Donut Chart
            st.markdown("#### ⚠️ Asset Health Ratio")
            healthy = summary['total_machines'] - summary['critical_count']
            fig_pie = go.Figure(data=[go.Pie(
                labels=['Healthy', 'Critical'],
                values=[healthy, summary['critical_count']],
                hole=.6,
                marker_colors=['#38a169', '#e53e3e']
            )])
            fig_pie.update_layout(
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                margin=dict(l=0, r=0, t=20, b=0),
                showlegend=True,
                legend=dict(orientation="h", yanchor="bottom", y=-0.2, xanchor="center", x=0.5),
                dragmode=False
            )
            st.plotly_chart(fig_pie, use_container_width=True, config={'displayModeBar': False})

        # 5. TABS FOR DETAILS & REPORTING
        st.markdown("<br>", unsafe_allow_html=True)
        tab1, tab2 = st.tabs(["📋 AI Generation & Dispatch", "🗄️ Raw Data Browser"])
        
        with tab1:
            st.markdown("### Executive Reporting Engine")
            st.write("Trigger the AI to analyze today's performance and dispatch the HTML report.")
            
            if st.button("🚀 Analyze & Dispatch Report", type="primary"):
                with st.spinner(f"Contacting {llm_provider} AI Engine..."):
                    llm_text = generate_llm_summary(summary)
                    
                with st.spinner("Rendering HTML Template..."):
                    html_report = build_html_report(summary, llm_text)
                    
                with st.spinner("Dispatching via SMTP..."):
                    email_sent = send_email(html_report)
                    
                if email_sent:
                    st.success("✅ **SUCCESS:** Report generated and emailed to management.")
                else:
                    st.warning("⚠️ **LOCAL SAVE:** Report generated and saved locally as 'output_report.html'. (SMTP delivery bypassed due to missing credentials).")
                    with st.expander("👁️ View Rendered Email Artifact (Local Preview)"):
                        st.components.v1.html(html_report, height=600, scrolling=True)
                
                st.markdown("#### 🤖 AI Generated Summary")
                st.info(llm_text)
                    
        with tab2:
            st.dataframe(combined_df, use_container_width=True)
