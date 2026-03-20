from __future__ import annotations

import re

from .models import AssignmentType, NormalizedDocument, SectionType


def infer_assignment_type(document: NormalizedDocument) -> AssignmentType:
    has_slides = document.source_type.value == "google_slides" or any(
        section.type == SectionType.SLIDE for section in document.sections
    )
    has_images = document.source_type.value == "screenshot_message" or any(
        section.type == SectionType.IMAGE_PAGE for section in document.sections
    )
    question_sections = [s for s in document.sections if s.type == SectionType.QUESTION]
    long_sections = [s for s in document.sections if s.word_count() >= 80]
    focus_sections = [
        section
        for section in document.sections
        if getattr(section, "page_role", None) is None
        or getattr(section.page_role, "value", None) == "student_work"
    ] or document.sections
    combined_text = "\n".join(section.content.lower() for section in focus_sections)
    math_hits = len(re.findall(r"\b\d+\s*[\+\-\*/x×÷]\s*\d+(?:\s*=\s*\d+)?", combined_text))
    choice_hits = len(re.findall(r"\b[a-d]\)", combined_text)) + len(
        re.findall(r"\b(option|choose one|multiple choice|checkboxes?)\b", combined_text)
    )
    focus_word_count = sum(section.word_count() for section in focus_sections)
    math_symbol_hits = len(re.findall(r"[\+\-\*/×÷=]", combined_text))
    writing_clues = len(
        re.findall(
            r"\b(first|then|finally|because|today|write|paragraph|topic|sentence|detail)\b",
            combined_text,
        )
    )

    if has_slides:
        return AssignmentType.PRESENTATION
    if choice_hits >= 2:
        return AssignmentType.MULTIPLE_CHOICE
    if math_hits >= 3 and math_symbol_hits >= 6 and focus_word_count <= 120 and writing_clues <= 2:
        return AssignmentType.MATH
    if has_images and question_sections:
        return AssignmentType.MIXED
    if question_sections and long_sections:
        return AssignmentType.MIXED
    if question_sections:
        return AssignmentType.SHORT_ANSWER
    return AssignmentType.WRITING
