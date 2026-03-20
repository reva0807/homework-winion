from __future__ import annotations

from pathlib import Path

from .evaluator import HomeworkEvaluator
from .google_sources import FixtureGoogleSource, GoogleApiSource
from .models import PageRole
from .normalizer import infer_assignment_type
from .screenshot_sources import ScreenshotMessageSource


class HomeworkAgent:
    def __init__(self, fixtures_dir: str | Path = "fixtures") -> None:
        self.fixture_source = FixtureGoogleSource(Path(fixtures_dir))
        self.google_api_source = GoogleApiSource()
        self.screenshot_source = ScreenshotMessageSource()
        self.evaluator = HomeworkEvaluator()

    def review_url(self, url: str, slide_range: tuple[int, int] | None = None) -> dict:
        try:
            document = self.fixture_source.fetch(url, slide_range=slide_range)
        except FileNotFoundError:
            document = self.google_api_source.fetch(url, slide_range=slide_range)
        assignment_type = infer_assignment_type(document)
        result = self.evaluator.evaluate(document, assignment_type)
        return {
            "document": document.to_dict(),
            "evaluation": result.to_dict(),
        }

    def review_message_images(
        self,
        image_paths: list[str],
        page_role_hints: dict[PageRole, set[int]] | None = None,
    ) -> dict:
        document = self.screenshot_source.fetch_message(
            image_paths,
            page_role_hints=page_role_hints,
        )
        assignment_type = infer_assignment_type(document)
        result = self.evaluator.evaluate(document, assignment_type)
        return {
            "document": document.to_dict(),
            "evaluation": result.to_dict(),
            "report": self._build_image_report(result.to_dict()),
        }

    def _build_image_report(self, evaluation: dict) -> dict:
        return {
            "version": "1",
            "homework_type": evaluation.get("assignment_type"),
            "overall_score": evaluation.get("overall_score"),
            "what_you_did_well": self._select_positive_points(evaluation),
            "correction_suggestions": evaluation.get("correction_suggestions", []),
        }

    def _select_positive_points(self, evaluation: dict) -> list[str]:
        student_feedback = evaluation.get("student_feedback", [])
        if student_feedback:
            return student_feedback[:4]
        strengths = evaluation.get("strengths", [])
        preferred = [
            strength
            for strength in strengths
            if "real student work" not in strength.lower()
            and "screenshots from the same message" not in strength.lower()
            and "rubric pages were separated" not in strength.lower()
            and "example pages were treated" not in strength.lower()
        ]
        return preferred[:4]
