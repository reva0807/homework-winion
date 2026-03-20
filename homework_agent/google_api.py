from __future__ import annotations

from collections.abc import Iterable

import requests

from .auth import get_google_access_token
from .google_sources import InvalidSlideRangeError, UnsupportedGoogleUrlError, parse_google_file_reference
from .models import NormalizedDocument, Section, SectionType, SourceType


class GoogleApiError(RuntimeError):
    """Raised when a Google API request fails."""


def fetch_google_document(
    url: str, slide_range: tuple[int, int] | None = None, interactive_auth: bool = False
) -> NormalizedDocument:
    reference = parse_google_file_reference(url)
    access_token = get_google_access_token(interactive=interactive_auth)
    headers = {"Authorization": f"Bearer {access_token}"}

    if reference["source_type"] == SourceType.GOOGLE_SLIDES.value:
        response = requests.get(
            f"https://slides.googleapis.com/v1/presentations/{reference['file_id']}",
            headers=headers,
            timeout=30,
        )
        _raise_for_status(response, "Google Slides API")
        return normalize_slides_payload(response.json(), url, slide_range=slide_range)

    if reference["source_type"] == SourceType.GOOGLE_DOC.value:
        if slide_range is not None:
            raise InvalidSlideRangeError("Slide ranges are only supported for Google Slides.")
        response = requests.get(
            f"https://docs.googleapis.com/v1/documents/{reference['file_id']}",
            headers=headers,
            timeout=30,
        )
        _raise_for_status(response, "Google Docs API")
        return normalize_docs_payload(response.json(), url)

    raise UnsupportedGoogleUrlError(f"Unsupported source type: {reference['source_type']}")


def normalize_slides_payload(
    payload: dict, url: str, slide_range: tuple[int, int] | None = None
) -> NormalizedDocument:
    all_slides = payload.get("slides", [])
    total_slides = len(all_slides)
    if slide_range is not None:
        start, end = slide_range
        if start < 1 or end < start:
            raise InvalidSlideRangeError(
                f"Invalid slide range {start}-{end}. Expected positive slide numbers with start <= end."
            )
        if start > total_slides:
            raise InvalidSlideRangeError(
                f"Requested start slide {start} is beyond the deck length of {total_slides}."
            )
        selected_slides = all_slides[start - 1 : end]
    else:
        selected_slides = all_slides

    if not selected_slides:
        requested = f"{slide_range[0]}-{slide_range[1]}" if slide_range else "full deck"
        raise InvalidSlideRangeError(f"No slides found for requested range {requested}.")

    sections: list[Section] = []
    for index, slide in enumerate(selected_slides, start=1):
        original_number = index if slide_range is None else slide_range[0] + index - 1
        title, content_lines = _extract_slide_text(slide)
        notes = _extract_speaker_notes(slide)
        sections.append(
            Section(
                type=SectionType.SLIDE,
                title=title or f"Slide {original_number}",
                content="\n".join(content_lines).strip(),
                notes=notes,
                slide_number=original_number,
            )
        )

    return NormalizedDocument(
        title=payload.get("title", "Untitled presentation"),
        source_type=SourceType.GOOGLE_SLIDES,
        source_url=url,
        instructions=[],
        sections=sections,
        metadata={
            "presentation_id": payload.get("presentationId"),
            "slide_range": list(slide_range) if slide_range else None,
            "total_slides": total_slides,
            "source": "google_api",
        },
    )


def normalize_docs_payload(payload: dict, url: str) -> NormalizedDocument:
    sections: list[Section] = []
    for item in payload.get("body", {}).get("content", []):
        paragraph = item.get("paragraph")
        if paragraph:
            text = _extract_text_runs(paragraph.get("elements", []))
            if not text.strip():
                continue
            named_style = paragraph.get("paragraphStyle", {}).get("namedStyleType", "")
            section_type = SectionType.PARAGRAPH
            title = None
            if named_style.startswith("HEADING"):
                section_type = SectionType.HEADING
                title = text.strip()
            sections.append(
                Section(type=section_type, title=title, content=text.strip())
            )

        table = item.get("table")
        if table:
            rows: list[str] = []
            for row in table.get("tableRows", []):
                cells: list[str] = []
                for cell in row.get("tableCells", []):
                    cell_text_parts: list[str] = []
                    for cell_item in cell.get("content", []):
                        cell_paragraph = cell_item.get("paragraph")
                        if cell_paragraph:
                            cell_text_parts.append(
                                _extract_text_runs(cell_paragraph.get("elements", [])).strip()
                            )
                    cell_text = " ".join(part for part in cell_text_parts if part)
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                sections.append(
                    Section(
                        type=SectionType.PARAGRAPH,
                        title="Table",
                        content="\n".join(rows),
                    )
                )

    return NormalizedDocument(
        title=payload.get("title", "Untitled document"),
        source_type=SourceType.GOOGLE_DOC,
        source_url=url,
        instructions=[],
        sections=sections,
        metadata={
            "document_id": payload.get("documentId"),
            "source": "google_api",
        },
    )


def _extract_slide_text(slide: dict) -> tuple[str | None, list[str]]:
    title: str | None = None
    body_lines: list[str] = []
    for element in slide.get("pageElements", []):
        shape = element.get("shape")
        if not shape:
            continue
        text = _extract_text_runs(shape.get("text", {}).get("textElements", []))
        cleaned = text.strip()
        if not cleaned:
            continue
        placeholder_type = (
            shape.get("placeholder", {}).get("type")
            or shape.get("shapeProperties", {})
            .get("shapeBackgroundFill", {})
            .get("propertyState")
        )
        if title is None and _looks_like_title(placeholder_type, cleaned):
            title = cleaned
        else:
            body_lines.append(cleaned)
    return title, body_lines


def _extract_speaker_notes(slide: dict) -> list[str]:
    notes: list[str] = []
    notes_page = slide.get("slideProperties", {}).get("notesPage")
    if not notes_page:
        return notes
    for element in notes_page.get("pageElements", []):
        shape = element.get("shape")
        if not shape:
            continue
        text = _extract_text_runs(shape.get("text", {}).get("textElements", []))
        cleaned = text.strip()
        if cleaned:
            notes.append(cleaned)
    return notes


def _extract_text_runs(elements: Iterable[dict]) -> str:
    parts: list[str] = []
    for element in elements:
        text_run = element.get("textRun")
        if text_run:
            parts.append(text_run.get("content", ""))
    return "".join(parts).replace("\u000b", "\n")


def _looks_like_title(placeholder_type: str | None, text: str) -> bool:
    if placeholder_type in {"TITLE", "CENTERED_TITLE", "SUBTITLE"}:
        return True
    return len(text.splitlines()) == 1 and len(text.split()) <= 12


def _raise_for_status(response: requests.Response, label: str) -> None:
    if response.ok:
        return
    detail = response.text.strip()
    raise GoogleApiError(f"{label} request failed with {response.status_code}: {detail}")
