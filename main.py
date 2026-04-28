"""
============================================================
Daily Plant Downtime Report — Automated Pipeline
============================================================
Scans /reports for CSV files, analyzes machine downtime,
generates an LLM-powered executive summary, and emails
a formatted HTML report to the Plant Manager.

Author : Automated Production Intelligence System
Version: 1.0.0
Python : 3.10+
============================================================
"""

import os
import sys
import json
import time
import logging
import smtplib
import glob
from pathlib import Path
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import pandas as pd
from dotenv import load_dotenv


# ============================================================
# 1. CONFIGURATION & LOGGING
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
REPORTS_DIR = BASE_DIR / "reports"
# Load environment variables
load_dotenv(BASE_DIR / ".env")

# Configure logging — console only
logger = logging.getLogger("PlantReport")
logger.setLevel(logging.INFO)

console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter(
    "%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S"
))

# Prevent duplicate logs when Streamlit reloads the module
if not logger.handlers:
    logger.addHandler(console_handler)

# Read config from env
# LLM_PROVIDER is fetched dynamically inside the function
DOWNTIME_THRESHOLD = int(os.getenv("DOWNTIME_THRESHOLD_MINUTES", "30"))


# ============================================================
# 2. DATA INGESTION
# ============================================================

def ingest_csv_files() -> pd.DataFrame:
    """Scan /reports directory, read all CSVs, and combine into one DataFrame."""

    logger.info("=" * 60)
    logger.info("STARTING DATA INGESTION")
    logger.info("=" * 60)

    # Check if reports directory exists
    if not REPORTS_DIR.exists():
        logger.error(f"Reports directory not found: {REPORTS_DIR}")
        raise FileNotFoundError(
            f"Reports directory does not exist: {REPORTS_DIR}\n"
            f"Please create the directory and place CSV files inside it."
        )

    # Find all CSV files
    csv_files = sorted(REPORTS_DIR.glob("*.csv"))

    if not csv_files:
        logger.error(f"No CSV files found in {REPORTS_DIR}")
        raise FileNotFoundError(
            f"No .csv files found in {REPORTS_DIR}\n"
            f"Expected CSV columns: machine_id, downtime_minutes, date"
        )

    logger.info(f"Found {len(csv_files)} CSV file(s) in {REPORTS_DIR}")

    # Read and combine all CSVs
    frames = []
    for csv_path in csv_files:
        try:
            df = pd.read_csv(csv_path)

            # Validate required columns
            required_cols = {"machine_id", "downtime_minutes", "date"}
            missing = required_cols - set(df.columns)
            if missing:
                logger.warning(
                    f"Skipping {csv_path.name} — missing columns: {missing}"
                )
                continue

            if df.empty:
                logger.warning(f"Skipping {csv_path.name} — file is empty")
                continue

            # Type enforcement
            df["downtime_minutes"] = pd.to_numeric(
                df["downtime_minutes"], errors="coerce"
            ).fillna(0).astype(int)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["source_file"] = csv_path.name

            frames.append(df)
            logger.info(
                f"  [OK] Loaded {csv_path.name} -- {len(df)} rows"
            )

        except pd.errors.EmptyDataError:
            logger.warning(f"Skipping {csv_path.name} — empty or corrupt file")
        except Exception as e:
            logger.error(f"Error reading {csv_path.name}: {e}")

    if not frames:
        logger.error("No valid data loaded from any CSV file")
        raise ValueError("All CSV files were empty or invalid")

    combined = pd.concat(frames, ignore_index=True)
    logger.info(f"Combined DataFrame: {len(combined)} total rows from {len(frames)} file(s)")
    return combined


# ============================================================
# 3. ANALYSIS ENGINE
# ============================================================

def analyze_downtime(df: pd.DataFrame) -> dict:
    """Analyze downtime data and produce a structured summary."""

    logger.info("=" * 60)
    logger.info("RUNNING ANALYSIS")
    logger.info("=" * 60)

    # Aggregate total downtime per machine
    machine_totals = (
        df.groupby("machine_id")["downtime_minutes"]
        .sum()
        .sort_values(ascending=False)
        .reset_index()
    )
    machine_totals.columns = ["machine_id", "total_downtime"]

    # Identify critical machines (above threshold)
    critical_machines = machine_totals[
        machine_totals["total_downtime"] > DOWNTIME_THRESHOLD
    ]["machine_id"].tolist()

    # Per-machine daily breakdown
    daily_breakdown = (
        df.groupby(["machine_id", "date"])["downtime_minutes"]
        .sum()
        .reset_index()
    )
    daily_critical = daily_breakdown[
        daily_breakdown["downtime_minutes"] > DOWNTIME_THRESHOLD
    ]

    # Top downtime machine
    top_machine = machine_totals.iloc[0]

    # Build summary
    summary = {
        "report_date": datetime.now().strftime("%Y-%m-%d"),
        "total_machines": int(df["machine_id"].nunique()),
        "total_records": int(len(df)),
        "total_downtime_minutes": int(machine_totals["total_downtime"].sum()),
        "average_downtime_per_machine": round(
            machine_totals["total_downtime"].mean(), 1
        ),
        "downtime_threshold": DOWNTIME_THRESHOLD,
        "critical_machines": critical_machines,
        "critical_count": len(critical_machines),
        "top_downtime": {
            "machine_id": str(top_machine["machine_id"]),
            "minutes": int(top_machine["total_downtime"]),
        },
        "machine_breakdown": machine_totals.to_dict(orient="records"),
        "daily_critical_events": len(daily_critical),
    }

    # Logging
    logger.info(f"  Total machines analyzed   : {summary['total_machines']}")
    logger.info(f"  Total downtime            : {summary['total_downtime_minutes']} min")
    logger.info(f"  Average per machine       : {summary['average_downtime_per_machine']} min")
    logger.info(f"  Critical machines (>{DOWNTIME_THRESHOLD} min): {summary['critical_count']}")
    for m in critical_machines:
        dt = machine_totals[machine_totals["machine_id"] == m]["total_downtime"].values[0]
        logger.warning(f"    [!] {m} -- {dt} min total downtime")
    logger.info(f"  Top downtime machine      : {summary['top_downtime']['machine_id']} ({summary['top_downtime']['minutes']} min)")

    return summary


# ============================================================
# 4. LLM INTEGRATION
# ============================================================

SYSTEM_PROMPT = """You are a Plant Operations Analyst. Convert structured data into a concise executive summary for a Plant Manager. Highlight risks and key actions.

Rules:
- Be professional, concise, and results-oriented
- Use proper Markdown formatting with bold text for emphasis
- Start with a 1-sentence operational overview
- Use a properly formatted bulleted list for 3-4 key findings
- End with 1 specific, actionable recommendation labeled "**RECOMMENDATION:**"
- Do NOT wrap the entire response in a code block.
- Keep the entire response under 200 words"""


def call_openai(payload: str) -> str:
    """Call OpenAI GPT API with retry logic."""
    import openai

    api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("OPENAI_MODEL", "gpt-4o")

    if not api_key or api_key.startswith("sk-your"):
        raise ValueError("OPENAI_API_KEY not configured in .env file")

    client = openai.OpenAI(api_key=api_key)

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Here is today's plant data:\n{payload}"},
        ],
        temperature=0.4,
        max_tokens=500,
    )
    return response.choices[0].message.content.strip()


def call_gemini(payload: str) -> str:
    """Call Google Gemini API with retry logic."""
    import google.generativeai as genai

    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

    if not api_key or api_key == "your-gemini-api-key-here":
        raise ValueError("GEMINI_API_KEY not configured in .env file")

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name=model_name,
        system_instruction=SYSTEM_PROMPT,
    )

    response = model.generate_content(
        f"Here is today's plant data:\n{payload}"
    )
    return response.text.strip()


def call_openrouter(payload: str) -> str:
    """Call OpenRouter API with retry logic."""
    import openai

    api_key = os.getenv("OPENROUTER_API_KEY")
    model = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3-8b-instruct")

    if not api_key or api_key == "your-openrouter-key-here":
        raise ValueError("OPENROUTER_API_KEY not configured in .env file")

    client = openai.OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Here is today's plant data:\n{payload}"},
        ],
        temperature=0.4,
        max_tokens=500,
    )
    return response.choices[0].message.content.strip()


def generate_llm_summary(summary: dict, max_retries: int = 3) -> str:
    """Send structured JSON to LLM and return executive summary text.
    Retries up to max_retries times on failure."""

    llm_provider = os.getenv("LLM_PROVIDER", "openrouter").lower()
    
    logger.info("=" * 60)
    logger.info(f"GENERATING LLM SUMMARY (provider: {llm_provider})")
    logger.info("=" * 60)

    # Build JSON payload
    payload = json.dumps(summary, indent=2, default=str)
    logger.info(f"  Payload size: {len(payload)} chars")

    # Select LLM provider
    if llm_provider == "openai":
        call_fn = call_openai
    elif llm_provider == "gemini":
        call_fn = call_gemini
    elif llm_provider == "openrouter":
        call_fn = call_openrouter
    else:
        raise ValueError(
            f"Unknown LLM_PROVIDER: '{llm_provider}'. Use 'openai', 'gemini', or 'openrouter'."
        )

    # Retry loop
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"  Attempt {attempt}/{max_retries}...")
            result = call_fn(payload)
            logger.info(f"  [OK] LLM response received ({len(result)} chars)")
            return result

        except Exception as e:
            last_error = e
            logger.error(f"  [FAIL] Attempt {attempt} failed: {type(e).__name__}: {e}")
            if attempt < max_retries:
                wait = 2 ** attempt  # exponential backoff: 2s, 4s, 8s
                logger.info(f"  Retrying in {wait}s...")
                time.sleep(wait)

    # All retries exhausted — generate a fallback summary
    logger.error(f"All {max_retries} LLM attempts failed. Using fallback summary.")
    return generate_fallback_summary(summary)


def generate_fallback_summary(summary: dict) -> str:
    """Generate a basic summary without LLM when API is unavailable."""

    critical = ", ".join(summary["critical_machines"]) or "None"
    top = summary["top_downtime"]

    return (
        f"AUTOMATED FALLBACK SUMMARY (LLM unavailable)\n\n"
        f"Today's plant report covers {summary['total_machines']} machines "
        f"with a total downtime of {summary['total_downtime_minutes']} minutes "
        f"(avg {summary['average_downtime_per_machine']} min/machine).\n\n"
        f"• Critical machines exceeding {summary['downtime_threshold']}-minute threshold: "
        f"{critical} ({summary['critical_count']} total)\n"
        f"• Highest downtime: {top['machine_id']} at {top['minutes']} minutes\n"
        f"• Total critical daily events: {summary['daily_critical_events']}\n\n"
        f"**RECOMMENDED ACTION:** Prioritize maintenance inspection on **{top['machine_id']}** "
        f"before the next shift to prevent cascading downtime."
    )


# ============================================================
# 5. HTML REPORT GENERATION
# ============================================================

def build_html_report(summary: dict, llm_text: str) -> str:
    """Build a clean, styled HTML email body."""

    logger.info("Building HTML report...")

    # Machine table rows
    table_rows = ""
    for m in summary["machine_breakdown"]:
        is_critical = m["total_downtime"] > DOWNTIME_THRESHOLD
        row_style = (
            "background-color: #fff5f5; color: #c53030;"
            if is_critical else ""
        )
        badge = (
            '<span style="background:#fed7d7;color:#c53030;padding:2px 10px;'
            'border-radius:12px;font-size:12px;font-weight:600;">CRITICAL</span>'
            if is_critical
            else '<span style="background:#c6f6d5;color:#276749;padding:2px 10px;'
                 'border-radius:12px;font-size:12px;font-weight:600;">OK</span>'
        )
        table_rows += f"""
        <tr style="{row_style}">
            <td style="padding:12px 16px;border-bottom:1px solid #e2e8f0;
                font-family:monospace;font-weight:600;">{m['machine_id']}</td>
            <td style="padding:12px 16px;border-bottom:1px solid #e2e8f0;
                text-align:center;font-weight:700;">{m['total_downtime']} min</td>
            <td style="padding:12px 16px;border-bottom:1px solid #e2e8f0;
                text-align:center;">{badge}</td>
        </tr>"""

    # Format LLM text — Convert Markdown to HTML
    import markdown
    llm_html = markdown.markdown(llm_text)

    report_date = datetime.now().strftime("%A, %B %d, %Y")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#f7fafc;font-family:'Segoe UI',Roboto,Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="max-width:680px;margin:0 auto;background:#ffffff;">

  <!-- Header -->
  <tr>
    <td style="background:linear-gradient(135deg,#1a365d,#2b6cb0);padding:32px 40px;">
      <h1 style="margin:0;color:#ffffff;font-size:24px;font-weight:700;">
        🏭 Daily Plant Downtime Report
      </h1>
      <p style="margin:8px 0 0;color:#bee3f8;font-size:14px;">{report_date}</p>
    </td>
  </tr>

  <!-- KPI Strip -->
  <tr>
    <td style="padding:0;">
      <table width="100%" cellpadding="0" cellspacing="0">
        <tr>
          <td style="width:33%;padding:20px;text-align:center;background:#ebf8ff;
              border-bottom:3px solid #3182ce;">
            <div style="font-size:28px;font-weight:800;color:#2b6cb0;">
              {summary['total_machines']}</div>
            <div style="font-size:12px;color:#4a5568;text-transform:uppercase;
              letter-spacing:1px;margin-top:4px;">Machines</div>
          </td>
          <td style="width:33%;padding:20px;text-align:center;background:#fff5f5;
              border-bottom:3px solid #e53e3e;">
            <div style="font-size:28px;font-weight:800;color:#c53030;">
              {summary['critical_count']}</div>
            <div style="font-size:12px;color:#4a5568;text-transform:uppercase;
              letter-spacing:1px;margin-top:4px;">Critical</div>
          </td>
          <td style="width:34%;padding:20px;text-align:center;background:#fffff0;
              border-bottom:3px solid #d69e2e;">
            <div style="font-size:28px;font-weight:800;color:#b7791f;">
              {summary['total_downtime_minutes']}</div>
            <div style="font-size:12px;color:#4a5568;text-transform:uppercase;
              letter-spacing:1px;margin-top:4px;">Total Downtime (min)</div>
          </td>
        </tr>
      </table>
    </td>
  </tr>

  <!-- Executive Summary -->
  <tr>
    <td style="padding:32px 40px;">
      <h2 style="margin:0 0 16px;font-size:18px;color:#1a365d;
          border-bottom:2px solid #e2e8f0;padding-bottom:10px;">
        📋 Executive Summary
      </h2>
      <div style="background:#f7fafc;border-left:4px solid #3182ce;padding:20px;
          border-radius:0 8px 8px 0;font-size:14px;line-height:1.8;color:#2d3748;">
        {llm_html}
      </div>
    </td>
  </tr>

  <!-- Machine Table -->
  <tr>
    <td style="padding:0 40px 32px;">
      <h2 style="margin:0 0 16px;font-size:18px;color:#1a365d;
          border-bottom:2px solid #e2e8f0;padding-bottom:10px;">
        ⚙️ Machine Breakdown
      </h2>
      <table width="100%" cellpadding="0" cellspacing="0"
          style="border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;">
        <thead>
          <tr style="background:#edf2f7;">
            <th style="padding:12px 16px;text-align:left;font-size:12px;
                text-transform:uppercase;letter-spacing:1px;color:#4a5568;
                border-bottom:2px solid #cbd5e0;">Machine ID</th>
            <th style="padding:12px 16px;text-align:center;font-size:12px;
                text-transform:uppercase;letter-spacing:1px;color:#4a5568;
                border-bottom:2px solid #cbd5e0;">Total Downtime</th>
            <th style="padding:12px 16px;text-align:center;font-size:12px;
                text-transform:uppercase;letter-spacing:1px;color:#4a5568;
                border-bottom:2px solid #cbd5e0;">Status</th>
          </tr>
        </thead>
        <tbody>{table_rows}</tbody>
      </table>
    </td>
  </tr>

  <!-- Footer -->
  <tr>
    <td style="background:#edf2f7;padding:20px 40px;text-align:center;">
      <p style="margin:0;font-size:12px;color:#718096;">
        Auto-generated by <strong>Production Intelligence System</strong> •
        {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
      </p>
      <p style="margin:6px 0 0;font-size:11px;color:#a0aec0;">
        Confidential — For internal use by Senior Leadership only
      </p>
    </td>
  </tr>

</table>
</body></html>"""

    # Save a local copy
    output_path = BASE_DIR / "output_report.html"
    output_path.write_text(html, encoding="utf-8")
    logger.info(f"  [OK] HTML report saved to {output_path}")

    return html


# ============================================================
# 6. EMAIL DELIVERY
# ============================================================

def send_email(html_body: str) -> bool:
    """Send the HTML report via SMTP email."""

    logger.info("=" * 60)
    logger.info("SENDING EMAIL")
    logger.info("=" * 60)

    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASSWORD", "")
    email_from = os.getenv("EMAIL_FROM", smtp_user)
    email_to = os.getenv("EMAIL_TO", "")
    email_subject = os.getenv(
        "EMAIL_SUBJECT",
        f"Daily Plant Downtime Report — {datetime.now().strftime('%Y-%m-%d')}"
    )

    # Validate email config
    if not smtp_user or not smtp_pass:
        logger.warning(
            "SMTP credentials not configured. "
            "Skipping email — report saved locally as output_report.html"
        )
        return False

    if not email_to:
        logger.warning("EMAIL_TO not configured. Skipping email send.")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = email_subject
        msg["From"] = email_from
        msg["To"] = email_to

        msg.attach(MIMEText(html_body, "html"))

        logger.info(f"  Connecting to {smtp_host}:{smtp_port}...")
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_user, smtp_pass)
            server.sendmail(email_from, email_to.split(","), msg.as_string())

        logger.info(f"  [OK] Email sent successfully to {email_to}")
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error("  [FAIL] SMTP authentication failed. Check SMTP_USER/SMTP_PASSWORD.")
    except smtplib.SMTPException as e:
        logger.error(f"  [FAIL] SMTP error: {e}")
    except Exception as e:
        logger.error(f"  [FAIL] Email sending failed: {type(e).__name__}: {e}")

    return False


# ============================================================
# MAIN PIPELINE
# ============================================================

def main():
    """Run the full pipeline: Ingest → Analyze → LLM → Report → Email."""

    logger.info("=" * 60)
    logger.info("    DAILY PLANT DOWNTIME REPORT - AUTOMATION PIPELINE")
    logger.info("=" * 60)
    logger.info(f"  Timestamp  : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"  LLM Provider: {LLM_PROVIDER}")
    logger.info(f"  Threshold  : {DOWNTIME_THRESHOLD} minutes")

    start_time = time.time()

    try:
        # Step 1: Ingest data
        df = ingest_csv_files()

        # Step 2: Analyze
        summary = analyze_downtime(df)

        # Step 3: Generate LLM summary
        llm_text = generate_llm_summary(summary)

        # Step 4: Build HTML report
        html_report = build_html_report(summary, llm_text)

        # Step 5: Send email
        email_sent = send_email(html_report)

        # Final status
        elapsed = round(time.time() - start_time, 2)
        logger.info("=" * 60)
        logger.info("PIPELINE COMPLETE")
        logger.info("=" * 60)
        logger.info(f"  Duration    : {elapsed}s")
        logger.info(f"  Machines    : {summary['total_machines']}")
        logger.info(f"  Critical    : {summary['critical_count']}")
        logger.info(f"  Email sent  : {'Yes' if email_sent else 'No (saved locally)'}")
        logger.info(f"  Report file : {BASE_DIR / 'output_report.html'}")

    except FileNotFoundError as e:
        logger.error(f"FILE ERROR: {e}")
        sys.exit(1)
    except ValueError as e:
        logger.error(f"DATA ERROR: {e}")
        sys.exit(1)
    except Exception as e:
        logger.error(f"UNEXPECTED ERROR: {type(e).__name__}: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
