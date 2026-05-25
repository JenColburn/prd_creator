"""
PMDataAnalyst CLI — entry point.

Phase 1 milestone: happy path runs end-to-end as a no-op. The CLI accepts a
PRD page ID, fetches the page via Confluence, prints the title and space key,
exits cleanly. No plan generation, no evidence gathering, no synthesis yet —
those land in Phases 2–5.

Usage:
    python analyst.py --prd <confluence-page-id>
    python analyst.py --prd 925892662 --publish        # Phase 5+
    python analyst.py --prd 925892662 --auto-approve   # testing only
"""

import argparse
import sys

from prd_reader import fetch_prd_by_id


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="analyst",
        description="PM Data Analyst — gather evidence and draft Confluence research pages from a PRD.",
    )
    parser.add_argument(
        "--prd",
        required=True,
        help="Confluence page ID for the PRD to research (e.g., 925892662).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        default=False,
        help="Publish drafts to Confluence. Default is preview-only (no Confluence writes).",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        default=False,
        help="Skip the plan-approval pause. Testing only — bypasses the human-in-the-loop checkpoint.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    prd = fetch_prd_by_id(args.prd)
    print(f"PRD: {prd['title']}")
    print(f"Space: {prd['space_key']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
