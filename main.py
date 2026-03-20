from __future__ import annotations

import argparse
import json
import sys

from homework_agent.auth import GoogleAuthError, login_with_google_oauth
from homework_agent.google_sources import InvalidSlideRangeError
from homework_agent.models import PageRole
from homework_agent.pipeline import HomeworkAgent
from homework_agent.screenshot_sources import ScreenshotSourceError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Review homework from a Google Doc or Google Slides URL."
    )
    parser.add_argument("url", nargs="?", help="Google Docs or Slides URL")
    parser.add_argument(
        "--fixtures-dir",
        default="fixtures",
        help="Directory containing JSON fixtures keyed by Google file id.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print the JSON output.",
    )
    parser.add_argument(
        "--slide-range",
        help="Optional slide range for Google Slides, for example 2-4.",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Run a minimal Google OAuth login and cache a token locally before fetching live docs/slides.",
    )
    parser.add_argument(
        "--images",
        nargs="+",
        help="Treat all listed screenshot files as one homework message with shared context.",
    )
    parser.add_argument(
        "--student-pages",
        help="Comma-separated page numbers or ranges to force as student work, for example 1,2,5-6.",
    )
    parser.add_argument(
        "--example-pages",
        help="Comma-separated page numbers or ranges to force as example pages.",
    )
    parser.add_argument(
        "--reference-pages",
        help="Comma-separated page numbers or ranges to force as reference pages.",
    )
    parser.add_argument(
        "--rubric-pages",
        help="Comma-separated page numbers or ranges to force as rubric pages.",
    )
    return parser


def parse_slide_range(raw_value: str | None) -> tuple[int, int] | None:
    if raw_value is None:
        return None
    if "-" not in raw_value:
        raise InvalidSlideRangeError(
            "Slide range must use start-end format, for example 2-4."
        )

    start_text, end_text = raw_value.split("-", 1)
    try:
        start = int(start_text.strip())
        end = int(end_text.strip())
    except ValueError as exc:
        raise InvalidSlideRangeError(
            "Slide range must contain whole numbers, for example 2-4."
        ) from exc
    return (start, end)


def parse_page_numbers(raw_value: str | None) -> set[int]:
    if not raw_value:
        return set()

    pages: set[int] = set()
    for chunk in raw_value.split(","):
        part = chunk.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            try:
                start = int(start_text.strip())
                end = int(end_text.strip())
            except ValueError as exc:
                raise ScreenshotSourceError(
                    f"Invalid page range '{part}'. Use whole numbers like 1-3."
                ) from exc
            if start < 1 or end < start:
                raise ScreenshotSourceError(
                    f"Invalid page range '{part}'. Expected positive page numbers with start <= end."
                )
            pages.update(range(start, end + 1))
        else:
            try:
                page = int(part)
            except ValueError as exc:
                raise ScreenshotSourceError(
                    f"Invalid page number '{part}'. Use whole numbers like 1 or 3."
                ) from exc
            if page < 1:
                raise ScreenshotSourceError(
                    f"Invalid page number '{part}'. Expected positive page numbers."
                )
            pages.add(page)
    return pages


def build_page_role_hints(args: argparse.Namespace) -> dict[PageRole, set[int]]:
    hints = {
        PageRole.STUDENT_WORK: parse_page_numbers(args.student_pages),
        PageRole.EXAMPLE: parse_page_numbers(args.example_pages),
        PageRole.REFERENCE: parse_page_numbers(args.reference_pages),
        PageRole.RUBRIC: parse_page_numbers(args.rubric_pages),
    }
    _validate_page_role_hints(hints)
    return {role: pages for role, pages in hints.items() if pages}


def _validate_page_role_hints(hints: dict[PageRole, set[int]]) -> None:
    seen: dict[int, PageRole] = {}
    for role, pages in hints.items():
        for page in pages:
            if page in seen:
                raise ScreenshotSourceError(
                    f"Page {page} was assigned to both '{seen[page].value}' and '{role.value}'."
                )
            seen[page] = role


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.login:
        token_path = login_with_google_oauth()
        print(
            json.dumps(
                {
                    "status": "ok",
                    "token_path": str(token_path),
                },
                indent=2,
            )
        )
        return
    if not args.url:
        if not args.images:
            parser.error("provide either a URL or --images")

    agent = HomeworkAgent(fixtures_dir=args.fixtures_dir)
    try:
        if args.images:
            page_role_hints = build_page_role_hints(args)
            result = agent.review_message_images(args.images, page_role_hints=page_role_hints)
        else:
            slide_range = parse_slide_range(args.slide_range)
            result = agent.review_url(args.url, slide_range=slide_range)
    except (InvalidSlideRangeError, GoogleAuthError, ScreenshotSourceError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2), file=sys.stderr)
        raise SystemExit(1) from exc
    if args.images:
        output = result["report"]
        if args.pretty:
            print(json.dumps(output, indent=2))
        else:
            print(json.dumps(output))
        return
    if args.pretty:
        print(json.dumps(result, indent=2))
    else:
        print(json.dumps(result))


if __name__ == "__main__":
    main()
