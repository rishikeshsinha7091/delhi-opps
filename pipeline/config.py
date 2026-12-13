"""Tunable settings. Everything a non-programmer might want to tweak lives here."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
LISTINGS_PATH = DATA_DIR / "listings.json"
EXTRACT_CACHE_PATH = DATA_DIR / "extract_cache.json"
RUN_LATEST_PATH = DATA_DIR / "runs" / "latest.json"
RUN_HISTORY_PATH = DATA_DIR / "runs" / "history.jsonl"
RUN_HISTORY_KEEP = 200

REPO_URL = os.environ.get("DELHIOPPS_REPO_URL", "https://github.com/delhi-opps")
USER_AGENT = f"DelhiOppsBot/0.1 (+{REPO_URL}; student project, low volume)"

# ---------- LLM ----------
# Default backend: GitHub Models (free, uses the workflow's GITHUB_TOKEN).
GITHUB_MODELS_URL = "https://models.github.ai/inference/chat/completions"
# GitHub's examples show different X-GitHub-Api-Version values; the first that returns JSON is kept.
# "" means "send no version header".
GITHUB_MODELS_API_VERSIONS = ["2026-03-10", "2022-11-28", ""]
GITHUB_MODEL = os.environ.get("DELHIOPPS_GITHUB_MODEL", "openai/gpt-4.1-mini")
GITHUB_MODELS_MIN_INTERVAL_S = 5.0  # stay well under the free tier's per-minute limit
# Optional upgrade: Claude Haiku 5.5, used instead when ANTHROPIC_API_KEY is set.
MODEL = "claude-haiku-5-5"
LLM_BATCH_SIZE = 8
LLM_MAX_CANDIDATES_PER_RUN = int(os.environ.get("DELHIOPPS_LLM_MAX", "60"))
LLM_TEXT_CHARS = 1500
MIN_RELEVANCE = 40  # extracted items below this score are not published
EXTRACT_CACHE_TTL_DAYS = 45  # forget cache entries not seen for this long

# ---------- HTTP politeness ----------
HTTP_TIMEOUT_S = 20
HTTP_MIN_INTERVAL_S = 3.0  # per host
HTTP_MAX_PAGES_PER_SOURCE = 6

# ---------- Tavily ----------
# Hard cap on Tavily searches per run. 8 x 120 runs/month = 960 < 1000 free credits.
TAVILY_BUDGET_PER_RUN = int(os.environ.get("DELHIOPPS_TAVILY_BUDGET", "8"))
TAVILY_MAX_PLATFORM_FALLBACKS = 2  # site-restricted searches when a platform can't be fetched
TAVILY_CAREER_COMPANIES_PER_RUN = 2
TAVILY_MAX_RESULTS = 10

# Rotated through: each run takes the next few entries (whatever budget is left).
# Ordered so VLSI dominates every rotation window.
SEARCH_QUERIES = [
    "VLSI internship 2027 India students apply",
    "RTL design verification intern Noida",
    "embedded systems internship Delhi NCR students",
    "semiconductor hackathon India 2027 students",
    "VLSI design internship Bangalore summer 2027",
    "edge AI hackathon India students 2027",
    "physical design intern India B.Tech",
    "FPGA hackathon India students",
    "analog layout internship India students",
    "embedded firmware intern Gurugram",
    "VLSI workshop event Delhi students",
    "TinyML edge AI internship India remote",
    "DFT design for test internship India",
    "semiconductor summer internship 2027 India ECE",
    "IoT embedded hackathon Delhi",
    "chip design contest India students 2027",
    "ASIC verification intern remote India",
    "semiconductor conference student registration India 2027",
]

# Listing platforms: used as Tavily domain fallbacks when direct fetch isn't allowed.
PLATFORM_FALLBACK_QUERIES = {
    "unstop.com": "VLSI embedded semiconductor hackathon competition",
    "devfolio.co": "hardware embedded AI hackathon India",
    "hack2skill.com": "embedded IoT semiconductor hackathon",
    "internshala.com": "VLSI embedded systems internship",
}

# Company career sites, searched via site-restricted search (rotated).
CAREER_SITES = {
    "Intel": ["jobs.intel.com", "intel.wd1.myworkdayjobs.com"],
    "Qualcomm": ["careers.qualcomm.com"],
    "Texas Instruments": ["careers.ti.com"],
    "NXP": ["nxp.wd3.myworkdayjobs.com", "nxp.com"],
    "STMicroelectronics": ["st.com"],
    "Synopsys": ["careers.synopsys.com"],
    "Cadence": ["cadence.wd1.myworkdayjobs.com", "cadence.com"],
    "Samsung": ["samsung.com", "sec.wd3.myworkdayjobs.com"],
    "Micron": ["careers.micron.com"],
    "MediaTek": ["careers.mediatek.com"],
    "Renesas": ["jobs.renesas.com", "renesas.wd3.myworkdayjobs.com"],
}
CAREER_QUERY = "{company} intern internship India Noida Bangalore 2027"

# ---------- Free keyword prefilter (before any LLM call) ----------
INCLUDE_KEYWORDS = [
    "vlsi", "rtl", "verilog", "systemverilog", "vhdl", "asic", "fpga", "soc", "dft",
    "physical design", "analog", "mixed signal", "mixed-signal", "layout", "verification",
    "uvm", "semiconductor", "chip", "silicon", "tapeout", "eda", "cadence", "synopsys",
    "embedded", "firmware", "microcontroller", "mcu", "arm", "risc-v", "riscv", "rtos",
    "iot", "edge ai", "tinyml", "edge computing", "hardware", "electronics", "ece",
    "pcb", "robotics", "signal processing", "dsp",
]
EXCLUDE_KEYWORDS = [
    "senior", "staff engineer", "principal", "manager", "director", "lead engineer",
    "10+ years", "8+ years", "5+ years", "sales executive", "telecaller",
]
