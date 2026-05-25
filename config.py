"""
Environment-loaded configuration for PMDataAnalyst.

Mirrors HelpGuideIntelligence/config.py — same env names where they overlap
(JIRA_URL, JIRA_USERNAME, JIRA_API_TOKEN, ANTHROPIC_API_KEY) so the two
projects can share a single Atlassian Cloud credential pair.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Claude API
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6")

# Atlassian Cloud (Jira + Confluence)
JIRA_URL = os.getenv("JIRA_URL", "")
JIRA_USERNAME = os.getenv("JIRA_USERNAME", "")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN", "")
CONFLUENCE_BASE_URL = os.getenv(
    "CONFLUENCE_BASE_URL",
    f"{JIRA_URL.rstrip('/')}/wiki" if JIRA_URL else "",
)

# Jira project keys — ON is the product board the analyst reads from for related tickets
ON_PROJECT_KEY = os.getenv("ON_PROJECT_KEY", "ON")

# Confluence prior-work search defaults (comma-separated space keys)
DEFAULT_CONFLUENCE_SPACES = [
    s.strip() for s in os.getenv("DEFAULT_CONFLUENCE_SPACES", "ATSOnboard").split(",") if s.strip()
]

# Local data source
BASE_DIR = Path(__file__).parent
FEEDBACK_PROCESSING_PATH = Path(os.getenv(
    "FEEDBACK_PROCESSING_PATH",
    str(BASE_DIR.parent / "FeedbackProcessing"),
))

DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
PROMPTS_DIR = BASE_DIR / "prompts"

DATA_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
