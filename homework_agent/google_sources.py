from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlparse

from .models import NormalizedDocument, Section, SectionType, SourceType


DOC_PATTERN = re.compile(r"/document/d/([a-zA-Z0-9-_]+)")
SLIDES_PATTERN = re.compile(r"/presentation/d/([a-zA-Z0-9-_]+)")


class UnsupportedGoogleUrlError(ValueError):
    """Raised when a URL is not a supported Google Doc or Slides link."""


class InvalidSlideRangeError(ValueError):
    """Raised when a requested slide range is invalid for the source deck."""


def parse_google_file_reference(url: str) -> dict[str, str]:
    parsed = urlparse(url)
    if "docs.google.com" not in parsed.netloc:
        raise UnsupportedGoogleUrlError(f"Unsupported Google host: {parsed.netloc}")

    doc_match = DOC_PATTERN.search(parsed.path)
    if doc_match:
        return {"source_type": SourceType.GOOGLE_DOC.value, "file_id": doc_match.group(1)}

    slides_match = SLIDES_PATTERN.search(parsed.path)
    if slides_match:
        return {"source_type": SourceType.GOOGLE_SLIDES.value, "file_id": slides_match.group(1)}

    raise UnsupportedGoogleUrlError(f"Unsupported Google Docs URL: {url}")


class GoogleSource(ABC):
    """Interface for loading a Google document into the normalized schema."""

    @abstractmethod
    def fetch(
        self, url: str, slide_range: tuple[int, int] | None = None
    ) -> NormalizedDocument:
        raise NotImplementedError


class FixtureGoogleSource(GoogleSource):
    """Temporary fixture-backed source used before wiring the Google APIs."""

    def __init__(self, fixtures_dir: Path) -> None:
        self.fixtures_dir = fixtures_dir

    def fetch(
        self, url: str, slide_range: tuple[int, int] | None = None
    ) -> NormalizedDocument:
        reference = parse_google_file_reference(url)
        fixture_name = f"{reference['file_id']}.json"
        fixture_path = self.fixtures_dir / fixture_name
        if not fixture_path.exists():
            raise FileNotFoundError(
                f"No fixture found for file id {reference['file_id']} at {fixture_path}"
            )

        payload = json.loads(fixture_path.read_text())
        source_type = SourceType(payload.get("source_type", reference["source_type"]))
        sections = [
            Section(
                type=SectionType(section["type"]),
                title=section.get("title"),
                prompt=section.get("prompt"),
                content=section.get("content", ""),
                notes=section.get("notes", []),
                slide_number=section.get("slide_number"),
            )
            for section in payload.get("sections", [])
        ]
        sections = _apply_slide_range(
            sections=sections,
            source_type=source_type,
            slide_range=slide_range,
        )
        return NormalizedDocument(
            title=payload["title"],
            source_type=source_type,
            source_url=url,
            student_grade_level=payload.get("student_grade_level"),
            instructions=payload.get("instructions", []),
            sections=sections,
            metadata={
                **payload.get("metadata", {}),
                "slide_range": list(slide_range) if slide_range else None,
            },
        )


class GoogleApiSource(GoogleSource):
    """Placeholder for the real Google Docs/Slides API implementation."""

    def fetch(
        self, url: str, slide_range: tuple[int, int] | None = None
    ) -> NormalizedDocument:
        from .google_api import fetch_google_document

        return fetch_google_document(url, slide_range=slide_range)


def _apply_slide_range(
    sections: list[Section],
    source_type: SourceType,
    slide_range: tuple[int, int] | None,
) -> list[Section]:
    if slide_range is None:
        return sections
    if source_type != SourceType.GOOGLE_SLIDES:
        raise InvalidSlideRangeError("Slide ranges are only supported for Google Slides.")

    start, end = slide_range
    if start < 1 or end < start:
        raise InvalidSlideRangeError(
            f"Invalid slide range {start}-{end}. Expected positive slide numbers with start <= end."
        )

    filtered = [
        section
        for section in sections
        if section.slide_number is not None and start <= section.slide_number <= end
    ]
    if not filtered:
        raise InvalidSlideRangeError(
            f"No slides found in requested range {start}-{end}."
        )
    return filtered
