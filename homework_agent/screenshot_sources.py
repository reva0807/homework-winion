from __future__ import annotations

import subprocess
from pathlib import Path

from .models import NormalizedDocument, PageRole, Section, SectionType, SourceType


class ScreenshotSourceError(RuntimeError):
    """Raised when screenshot ingestion or OCR fails."""


class ScreenshotMessageSource:
    def __init__(self, ocr_command: str = "tesseract") -> None:
        self.ocr_command = ocr_command

    def fetch_message(
        self,
        image_paths: list[str],
        page_role_hints: dict[PageRole, set[int]] | None = None,
    ) -> NormalizedDocument:
        if not image_paths:
            raise ScreenshotSourceError("At least one screenshot is required.")

        sections: list[Section] = []
        resolved_paths: list[str] = []
        for index, raw_path in enumerate(image_paths, start=1):
            path = Path(raw_path).expanduser().resolve()
            if not path.exists():
                raise ScreenshotSourceError(f"Screenshot not found: {path}")
            extracted_text = self._ocr_image(path)
            page_role = self._resolve_page_role(
                index=index,
                extracted_text=extracted_text,
                page_role_hints=page_role_hints,
            )
            sections.append(
                Section(
                    type=SectionType.IMAGE_PAGE,
                    title=f"Screenshot {index}",
                    content=extracted_text.strip(),
                    page_number=index,
                    image_path=str(path),
                    page_role=page_role,
                )
            )
            resolved_paths.append(str(path))

        return NormalizedDocument(
            title="Discord homework message",
            source_type=SourceType.SCREENSHOT_MESSAGE,
            source_url="discord_message",
            student_grade_level="3",
            sections=sections,
            metadata={
                "message_image_count": len(resolved_paths),
                "message_images": resolved_paths,
                "shared_context": True,
                "source": "discord_message",
                "page_role_hints": self._serialize_page_role_hints(page_role_hints),
                "page_roles": [
                    {
                        "page_number": section.page_number,
                        "page_role": section.page_role.value if section.page_role else PageRole.UNKNOWN.value,
                        "title": section.title,
                    }
                    for section in sections
                ],
            },
        )

    def _ocr_image(self, path: Path) -> str:
        try:
            completed = subprocess.run(
                [self.ocr_command, str(path), "stdout"],
                check=True,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise ScreenshotSourceError(
                f"OCR command '{self.ocr_command}' was not found. Install Tesseract to process screenshots."
            ) from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise ScreenshotSourceError(
                f"OCR failed for {path}: {stderr or 'unknown tesseract error'}"
            ) from exc

        return completed.stdout

    def _resolve_page_role(
        self,
        index: int,
        extracted_text: str,
        page_role_hints: dict[PageRole, set[int]] | None,
    ) -> PageRole:
        if page_role_hints:
            for role, pages in page_role_hints.items():
                if index in pages:
                    return role
            classified = self._classify_page_role(extracted_text)
            if (
                PageRole.STUDENT_WORK in page_role_hints
                and classified == PageRole.STUDENT_WORK
            ):
                return PageRole.UNKNOWN
            return classified
        return self._classify_page_role(extracted_text)

    def _classify_page_role(self, extracted_text: str) -> PageRole:
        lowered = extracted_text.lower()
        effectiveness_hits = lowered.count("effectiveness")
        if any(
            phrase in lowered
            for phrase in [
                "with a limited degree of effectiveness",
                "with some degree of effectiveness",
                "with a high degree of effectiveness",
                "correct grammar is used throughout",
                "correct punctuation is used throughout",
                "used throughout",
                "sentence types and",
                "all 5 senses are",
            ]
        ) or effectiveness_hits >= 3:
            return PageRole.RUBRIC
        if any(
            phrase in lowered
            for phrase in [
                "sample paragraph",
                "sample pavagraph",
                "topic sentence",
                "juicy sentences",
                "delicious prog",
            ]
        ):
            return PageRole.EXAMPLE
        if any(
            phrase in lowered
            for phrase in [
                "detail sentence #",
                "additional support",
                "transition to detail",
                "choose different types",
                "put tomato sauce",
            ]
        ):
            return PageRole.REFERENCE
        if len(lowered.split()) >= 40:
            return PageRole.STUDENT_WORK
        return PageRole.UNKNOWN

    def _serialize_page_role_hints(
        self, page_role_hints: dict[PageRole, set[int]] | None
    ) -> dict[str, list[int]]:
        if not page_role_hints:
            return {}
        return {
            role.value: sorted(pages)
            for role, pages in page_role_hints.items()
            if pages
        }
