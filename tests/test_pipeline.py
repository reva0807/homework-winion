import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from homework_agent.google_sources import (
    InvalidSlideRangeError,
    UnsupportedGoogleUrlError,
    parse_google_file_reference,
)
from homework_agent.google_api import normalize_docs_payload, normalize_slides_payload
from homework_agent.models import PageRole
from homework_agent.pipeline import HomeworkAgent
from homework_agent.screenshot_sources import ScreenshotMessageSource, ScreenshotSourceError


class GoogleReferenceTests(unittest.TestCase):
    def test_parse_google_doc_url(self) -> None:
        result = parse_google_file_reference(
            "https://docs.google.com/document/d/doc-essay-001/edit"
        )
        self.assertEqual(
            result, {"source_type": "google_doc", "file_id": "doc-essay-001"}
        )

    def test_parse_google_slides_url(self) -> None:
        result = parse_google_file_reference(
            "https://docs.google.com/presentation/d/slides-solar-001/edit"
        )
        self.assertEqual(
            result, {"source_type": "google_slides", "file_id": "slides-solar-001"}
        )

    def test_reject_non_google_url(self) -> None:
        with self.assertRaises(UnsupportedGoogleUrlError):
            parse_google_file_reference("https://example.com/file/123")


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = HomeworkAgent(fixtures_dir="fixtures")

    def test_review_doc_fixture(self) -> None:
        result = self.agent.review_url(
            "https://docs.google.com/document/d/doc-essay-001/edit"
        )
        self.assertEqual(result["evaluation"]["assignment_type"], "writing")
        self.assertFalse(result["evaluation"]["needs_human_review"])

    def test_review_slides_fixture(self) -> None:
        result = self.agent.review_url(
            "https://docs.google.com/presentation/d/slides-solar-001/edit"
        )
        self.assertEqual(result["evaluation"]["assignment_type"], "presentation")
        self.assertIn("summary", result["evaluation"])

    def test_review_slides_fixture_range(self) -> None:
        result = self.agent.review_url(
            "https://docs.google.com/presentation/d/slides-solar-001/edit",
            slide_range=(2, 3),
        )
        self.assertEqual(len(result["document"]["sections"]), 2)
        self.assertEqual(
            [section["slide_number"] for section in result["document"]["sections"]],
            [2, 3],
        )

    def test_reject_slide_range_for_doc(self) -> None:
        with self.assertRaises(InvalidSlideRangeError):
            self.agent.review_url(
                "https://docs.google.com/document/d/doc-essay-001/edit",
                slide_range=(1, 2),
            )

    def test_review_message_images_shares_context(self) -> None:
        class StubScreenshotSource:
            def fetch_message(self, image_paths: list[str], page_role_hints=None):
                from homework_agent.models import (
                    NormalizedDocument,
                    PageRole,
                    Section,
                    SectionType,
                    SourceType,
                )

                return NormalizedDocument(
                    title="Discord homework message",
                    source_type=SourceType.SCREENSHOT_MESSAGE,
                    source_url="discord_message",
                    student_grade_level="3",
                    sections=[
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 1",
                            content="Part one of the homework response.",
                            page_number=1,
                            image_path=image_paths[0],
                            page_role=PageRole.STUDENT_WORK,
                        ),
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 2",
                            content="Part two continues the same assignment.",
                            page_number=2,
                            image_path=image_paths[1],
                            page_role=PageRole.REFERENCE,
                        ),
                    ],
                    metadata={"shared_context": True, "message_images": image_paths},
                )

        self.agent.screenshot_source = StubScreenshotSource()
        result = self.agent.review_message_images(["one.png", "two.png"])
        self.assertEqual(result["document"]["source_type"], "screenshot_message")
        self.assertTrue(result["document"]["metadata"]["shared_context"])
        self.assertEqual(len(result["document"]["sections"]), 2)
        self.assertIn("shared across pages", " ".join(result["evaluation"]["strengths"]))
        self.assertEqual(result["evaluation"]["page_roles"][0]["page_role"], "student_work")
        self.assertIn("Grade 3", result["evaluation"]["summary"])
        self.assertEqual(result["evaluation"]["correction_suggestions"], [])
        self.assertIn("report", result)

    def test_correction_suggestions_are_selective(self) -> None:
        class StubScreenshotSource:
            def fetch_message(self, image_paths: list[str], page_role_hints=None):
                from homework_agent.models import (
                    NormalizedDocument,
                    PageRole,
                    Section,
                    SectionType,
                    SourceType,
                )

                return NormalizedDocument(
                    title="Discord homework message",
                    source_type=SourceType.SCREENSHOT_MESSAGE,
                    source_url="discord_message",
                    student_grade_level="3",
                    sections=[
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 1",
                            content=(
                                "Put it in the oven when you put it out make sure the dough is hard\n"
                                "Finally add toppings for example if you want mushroom pizza then add mushrooms"
                            ),
                            page_number=1,
                            image_path=image_paths[0],
                            page_role=PageRole.STUDENT_WORK,
                        ),
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 2",
                            content="Sample paragraph with support material.",
                            page_number=2,
                            image_path=image_paths[1],
                            page_role=PageRole.EXAMPLE,
                        ),
                    ],
                )

        self.agent.screenshot_source = StubScreenshotSource()
        result = self.agent.review_message_images(["one.png", "two.png"])
        correction_suggestions = result["evaluation"]["correction_suggestions"]
        self.assertEqual(len(correction_suggestions), 2)
        self.assertTrue(all(item["page_number"] == 1 for item in correction_suggestions))
        self.assertIn("overall_score", result["report"])

    def test_review_message_images_accepts_manual_page_roles(self) -> None:
        class StubScreenshotSource:
            def fetch_message(self, image_paths: list[str], page_role_hints=None):
                from homework_agent.models import (
                    NormalizedDocument,
                    PageRole,
                    Section,
                    SectionType,
                    SourceType,
                )

                self.page_role_hints = page_role_hints
                return NormalizedDocument(
                    title="Discord homework message",
                    source_type=SourceType.SCREENSHOT_MESSAGE,
                    source_url="discord_message",
                    student_grade_level="3",
                    sections=[
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 1",
                            content="Student work page one.",
                            page_number=1,
                            image_path=image_paths[0],
                            page_role=PageRole.STUDENT_WORK,
                        ),
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 2",
                            content="Support page two.",
                            page_number=2,
                            image_path=image_paths[1],
                            page_role=PageRole.REFERENCE,
                        ),
                    ],
                )

        stub = StubScreenshotSource()
        self.agent.screenshot_source = stub
        self.agent.review_message_images(
            ["one.png", "two.png"],
            page_role_hints={PageRole.STUDENT_WORK: {1, 2}},
        )
        self.assertEqual(stub.page_role_hints[PageRole.STUDENT_WORK], {1, 2})

    def test_math_homework_type_and_report(self) -> None:
        class StubScreenshotSource:
            def fetch_message(self, image_paths: list[str], page_role_hints=None):
                from homework_agent.models import (
                    NormalizedDocument,
                    PageRole,
                    Section,
                    SectionType,
                    SourceType,
                )

                return NormalizedDocument(
                    title="Math homework",
                    source_type=SourceType.SCREENSHOT_MESSAGE,
                    source_url="discord_message",
                    student_grade_level="3",
                    sections=[
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 1",
                            content="1 + 2 = 3\n5 + 4 = 8\n7 - 2 = 5",
                            page_number=1,
                            image_path=image_paths[0],
                            page_role=PageRole.STUDENT_WORK,
                        )
                    ],
                )

        self.agent.screenshot_source = StubScreenshotSource()
        result = self.agent.review_message_images(["math.png"])
        self.assertEqual(result["report"]["homework_type"], "math")
        self.assertGreaterEqual(len(result["report"]["correction_suggestions"]), 1)

    def test_multiple_choice_homework_type_and_report(self) -> None:
        class StubScreenshotSource:
            def fetch_message(self, image_paths: list[str], page_role_hints=None):
                from homework_agent.models import (
                    NormalizedDocument,
                    PageRole,
                    Section,
                    SectionType,
                    SourceType,
                )

                return NormalizedDocument(
                    title="Quiz homework",
                    source_type=SourceType.SCREENSHOT_MESSAGE,
                    source_url="discord_message",
                    student_grade_level="3",
                    sections=[
                        Section(
                            type=SectionType.IMAGE_PAGE,
                            title="Screenshot 1",
                            content="Choose one:\nA) Dog\nB) Cat\nC) Fish\nChoose one:\nA) Red\nB) Blue\nC) Green",
                            page_number=1,
                            image_path=image_paths[0],
                            page_role=PageRole.STUDENT_WORK,
                        )
                    ],
                )

        self.agent.screenshot_source = StubScreenshotSource()
        result = self.agent.review_message_images(["quiz.png"])
        self.assertEqual(result["report"]["homework_type"], "multiple_choice")


class GoogleApiNormalizationTests(unittest.TestCase):
    def test_normalize_slides_payload_with_range(self) -> None:
        payload = {
            "presentationId": "abc123",
            "title": "Deck",
            "slides": [
                {
                    "pageElements": [
                        {
                            "shape": {
                                "placeholder": {"type": "TITLE"},
                                "text": {"textElements": [{"textRun": {"content": "One"}}]},
                            }
                        }
                    ]
                },
                {
                    "pageElements": [
                        {
                            "shape": {
                                "placeholder": {"type": "TITLE"},
                                "text": {"textElements": [{"textRun": {"content": "Two"}}]},
                            }
                        },
                        {
                            "shape": {
                                "text": {
                                    "textElements": [
                                        {"textRun": {"content": "Body text for slide two."}}
                                    ]
                                }
                            }
                        },
                    ]
                },
            ],
        }
        document = normalize_slides_payload(
            payload,
            "https://docs.google.com/presentation/d/abc123/edit",
            slide_range=(2, 2),
        )
        self.assertEqual(document.sections[0].slide_number, 2)
        self.assertEqual(document.sections[0].title, "Two")
        self.assertIn("Body text", document.sections[0].content)

    def test_normalize_docs_payload(self) -> None:
        payload = {
            "documentId": "doc123",
            "title": "Doc",
            "body": {
                "content": [
                    {
                        "paragraph": {
                            "paragraphStyle": {"namedStyleType": "HEADING_1"},
                            "elements": [{"textRun": {"content": "My Heading"}}],
                        }
                    },
                    {
                        "paragraph": {
                            "elements": [{"textRun": {"content": "Paragraph text."}}]
                        }
                    },
                ]
            },
        }
        document = normalize_docs_payload(
            payload,
            "https://docs.google.com/document/d/doc123/edit",
        )
        self.assertEqual(document.title, "Doc")
        self.assertEqual(document.sections[0].type.value, "heading")
        self.assertEqual(document.sections[1].content, "Paragraph text.")


class ScreenshotSourceTests(unittest.TestCase):
    def test_fetch_message_requires_images(self) -> None:
        source = ScreenshotMessageSource()
        with self.assertRaises(ScreenshotSourceError):
            source.fetch_message([])

    def test_fetch_message_builds_shared_document(self) -> None:
        class FakeScreenshotSource(ScreenshotMessageSource):
            def _ocr_image(self, path: Path) -> str:
                return f"text from {path.name}"

        with TemporaryDirectory() as temp_dir:
            first = Path(temp_dir) / "page1.png"
            second = Path(temp_dir) / "page2.png"
            first.write_text("fake")
            second.write_text("fake")
            source = FakeScreenshotSource()
            document = source.fetch_message([str(first), str(second)])
            self.assertEqual(document.source_type.value, "screenshot_message")
            self.assertEqual(document.metadata["message_image_count"], 2)
            self.assertTrue(document.metadata["shared_context"])
            self.assertEqual(document.sections[0].page_number, 1)
            self.assertEqual(document.sections[1].page_number, 2)
            self.assertIn("page1.png", document.sections[0].content)

    def test_fetch_message_uses_manual_page_role_hints(self) -> None:
        class FakeScreenshotSource(ScreenshotMessageSource):
            def _ocr_image(self, path: Path) -> str:
                return "sample text from screenshot"

        with TemporaryDirectory() as temp_dir:
            first = Path(temp_dir) / "page1.png"
            second = Path(temp_dir) / "page2.png"
            first.write_text("fake")
            second.write_text("fake")
            source = FakeScreenshotSource()
            document = source.fetch_message(
                [str(first), str(second)],
                page_role_hints={PageRole.STUDENT_WORK: {1}, PageRole.RUBRIC: {2}},
            )
            self.assertEqual(document.sections[0].page_role, PageRole.STUDENT_WORK)
            self.assertEqual(document.sections[1].page_role, PageRole.RUBRIC)

    def test_student_work_hints_prevent_unlabeled_pages_from_auto_promoting(self) -> None:
        class FakeScreenshotSource(ScreenshotMessageSource):
            def _ocr_image(self, path: Path) -> str:
                return "This is a long student-like paragraph with enough words to look like student work."

        with TemporaryDirectory() as temp_dir:
            first = Path(temp_dir) / "page1.png"
            second = Path(temp_dir) / "page2.png"
            first.write_text("fake")
            second.write_text("fake")
            source = FakeScreenshotSource()
            document = source.fetch_message(
                [str(first), str(second)],
                page_role_hints={PageRole.STUDENT_WORK: {1}},
            )
            self.assertEqual(document.sections[0].page_role, PageRole.STUDENT_WORK)
            self.assertEqual(document.sections[1].page_role, PageRole.UNKNOWN)

    def test_classify_page_roles(self) -> None:
        source = ScreenshotMessageSource()
        self.assertEqual(
            source._classify_page_role("Correct grammar is used throughout the writing"),
            PageRole.RUBRIC,
        )


if __name__ == "__main__":
    unittest.main()
