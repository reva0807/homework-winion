from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class SourceType(str, Enum):
    GOOGLE_DOC = "google_doc"
    GOOGLE_SLIDES = "google_slides"
    FIXTURE = "fixture"
    SCREENSHOT_MESSAGE = "screenshot_message"


class SectionType(str, Enum):
    HEADING = "heading"
    INSTRUCTIONS = "instructions"
    QUESTION = "question"
    ANSWER = "answer"
    SLIDE = "slide"
    BULLET_LIST = "bullet_list"
    PARAGRAPH = "paragraph"
    IMAGE_PAGE = "image_page"


class PageRole(str, Enum):
    STUDENT_WORK = "student_work"
    EXAMPLE = "example"
    REFERENCE = "reference"
    RUBRIC = "rubric"
    UNKNOWN = "unknown"


class AssignmentType(str, Enum):
    SHORT_ANSWER = "short_answer"
    WRITING = "writing"
    MATH = "math"
    MULTIPLE_CHOICE = "multiple_choice"
    PRESENTATION = "presentation"
    MIXED = "mixed"


class IssueSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ACTION_REQUIRED = "action_required"


@dataclass
class Section:
    type: SectionType
    title: str | None = None
    prompt: str | None = None
    content: str = ""
    notes: list[str] = field(default_factory=list)
    slide_number: int | None = None
    page_number: int | None = None
    image_path: str | None = None
    page_role: PageRole | None = None

    def word_count(self) -> int:
        return len([word for word in self.content.split() if word.strip()])

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["type"] = self.type.value
        payload["page_role"] = self.page_role.value if self.page_role else None
        return payload


@dataclass
class NormalizedDocument:
    title: str
    source_type: SourceType
    source_url: str
    student_grade_level: str | None = None
    instructions: list[str] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def total_word_count(self) -> int:
        return sum(section.word_count() for section in self.sections)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["source_type"] = self.source_type.value
        payload["sections"] = [section.to_dict() for section in self.sections]
        return payload


@dataclass
class EvaluationIssue:
    severity: IssueSeverity
    title: str
    detail: str
    section_title: str | None = None
    page_number: int | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["severity"] = self.severity.value
        return payload


@dataclass
class CorrectionSuggestion:
    page_number: int | None
    level: str
    source_excerpt: str
    suggestion: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RubricScore:
    score_out_of_4: float
    percentage: int
    label: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationResult:
    assignment_type: AssignmentType
    summary: str
    strengths: list[str]
    issues: list[EvaluationIssue]
    suggestions: list[str]
    parent_summary: str
    confidence: float
    needs_human_review: bool
    page_roles: list[dict[str, Any]] = field(default_factory=list)
    student_feedback: list[str] = field(default_factory=list)
    correction_suggestions: list[CorrectionSuggestion] = field(default_factory=list)
    overall_score: RubricScore | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["assignment_type"] = self.assignment_type.value
        payload["issues"] = [issue.to_dict() for issue in self.issues]
        payload["correction_suggestions"] = [
            suggestion.to_dict() for suggestion in self.correction_suggestions
        ]
        payload["overall_score"] = (
            self.overall_score.to_dict() if self.overall_score is not None else None
        )
        return payload
