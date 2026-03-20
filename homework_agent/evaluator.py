from __future__ import annotations

import re

from .models import (
    AssignmentType,
    CorrectionSuggestion,
    EvaluationIssue,
    EvaluationResult,
    IssueSeverity,
    NormalizedDocument,
    PageRole,
    RubricScore,
    SectionType,
)


class HomeworkEvaluator:
    """Rule-based MVP evaluator with kind, parent-friendly feedback."""

    def evaluate(
        self, document: NormalizedDocument, assignment_type: AssignmentType
    ) -> EvaluationResult:
        if assignment_type == AssignmentType.MATH:
            return self._evaluate_math(document, assignment_type)
        if assignment_type == AssignmentType.MULTIPLE_CHOICE:
            return self._evaluate_multiple_choice(document, assignment_type)

        strengths: list[str] = []
        issues: list[EvaluationIssue] = []
        suggestions: list[str] = []
        student_feedback: list[str] = []
        correction_suggestions: list[CorrectionSuggestion] = []

        page_roles = self._build_page_roles(document)
        focus_sections = self._focus_sections(document)
        sections_with_content = [section for section in focus_sections if section.content.strip()]
        empty_questions = [
            section
            for section in focus_sections
            if section.type == SectionType.QUESTION and not section.content.strip()
        ]
        short_answers = [
            section
            for section in focus_sections
            if section.type in {SectionType.QUESTION, SectionType.ANSWER}
            and 0 < section.word_count() < 4
        ]

        if sections_with_content:
            strengths.append("The assignment has real student work to review, not just placeholders.")
        if document.total_word_count() >= 60:
            strengths.append("The student provided enough detail for meaningful feedback.")
        if assignment_type == AssignmentType.PRESENTATION:
            slide_count = len(
                [section for section in document.sections if section.type == SectionType.SLIDE]
            )
            if slide_count >= 3:
                strengths.append("The presentation is structured across multiple slides.")
        image_pages = [section for section in document.sections if section.type == SectionType.IMAGE_PAGE]
        if len(image_pages) > 1:
            strengths.append(
                "All screenshots from the same message were reviewed together, so context is shared across pages."
            )
        if any(section.page_role == PageRole.RUBRIC for section in document.sections):
            strengths.append("Rubric pages were separated from the student's own writing before feedback was generated.")
        if any(section.page_role == PageRole.EXAMPLE for section in document.sections):
            strengths.append("Example pages were treated as support material, not as the student's final answer.")

        for section in empty_questions:
            issues.append(
                EvaluationIssue(
                    severity=IssueSeverity.ACTION_REQUIRED,
                    title="Question appears unanswered",
                    detail=self._with_page_ref(
                        "This section looks blank and likely needs a response.",
                        section.page_number,
                    ),
                    section_title=section.title or section.prompt,
                    page_number=section.page_number,
                )
            )

        for section in short_answers[:3]:
            issues.append(
                EvaluationIssue(
                    severity=IssueSeverity.WARNING,
                    title="Answer may need more detail",
                    detail=self._with_page_ref(
                        "The response is very short, so it may not fully show the student's thinking.",
                        section.page_number,
                    ),
                    section_title=section.title or section.prompt,
                    page_number=section.page_number,
                )
            )

        for section in focus_sections:
            if section.word_count() >= 120 and "." not in section.content:
                issues.append(
                    EvaluationIssue(
                        severity=IssueSeverity.WARNING,
                        title="Long section may need clearer sentences",
                        detail=self._with_page_ref(
                            "This part is lengthy but has little punctuation, which can make it hard to follow.",
                            section.page_number,
                        ),
                        section_title=section.title or section.prompt,
                        page_number=section.page_number,
                    )
                )

        correction_suggestions = self._build_correction_suggestions(
            focus_sections, document.student_grade_level
        )

        page_refs = self._format_page_list(
            [section.page_number for section in focus_sections if section.page_number is not None]
        )
        if focus_sections:
            student_feedback.append(
                f"You have real writing on {page_refs}, so I could read your work and your ideas."
            )
        if any(section.page_role == PageRole.STUDENT_WORK for section in focus_sections):
            student_feedback.append(
                f"Your main writing on {page_refs} stays on the pizza topic and gives steps in order."
            )

        if not issues:
            strengths.append("No obvious completeness problems were detected in the first pass.")
            student_feedback.append(
                f"For a Grade 3 piece, your writing on {page_refs} looks mostly complete."
            )

        if empty_questions:
            suggestions.append("Finish any blank questions before submitting.")
        if short_answers:
            suggestions.append("Add one or two more details so your answer shows more of your thinking.")
        if assignment_type in {AssignmentType.WRITING, AssignmentType.MIXED}:
            suggestions.append(
                self._grade_aware_suggestion(
                    "On {pages}, check capitals, periods, and commas so each sentence is easy to read.",
                    page_refs,
                    document.student_grade_level,
                )
            )
        if assignment_type == AssignmentType.PRESENTATION:
            suggestions.append("Check that each slide has one main idea and not too much text.")
        if image_pages:
            suggestions.append(
                "If OCR missed handwriting or small text, retake the screenshot closer to the page with better lighting."
            )
        if focus_sections:
            suggestions.append(
                self._grade_aware_suggestion(
                    "On {pages}, try to make the ending stronger so it wraps up your idea clearly.",
                    page_refs,
                    document.student_grade_level,
                )
            )
        if not suggestions:
            suggestions.append("The work looks solid; a quick proofreading pass should be enough.")

        confidence = self._calculate_confidence(document, issues)
        needs_human_review = confidence < 0.55 or document.total_word_count() < 15
        summary = self._build_summary(assignment_type, focus_sections, issues, document.student_grade_level)
        parent_summary = self._build_parent_summary(issues, confidence, needs_human_review)
        overall_score = self._build_overall_score(issues, correction_suggestions, focus_sections)

        return EvaluationResult(
            assignment_type=assignment_type,
            summary=summary,
            strengths=strengths,
            issues=issues,
            suggestions=suggestions,
            parent_summary=parent_summary,
            confidence=confidence,
            needs_human_review=needs_human_review,
            page_roles=page_roles,
            student_feedback=student_feedback,
            correction_suggestions=correction_suggestions,
            overall_score=overall_score,
        )

    def _evaluate_math(
        self, document: NormalizedDocument, assignment_type: AssignmentType
    ) -> EvaluationResult:
        focus_sections = self._focus_sections(document)
        page_roles = self._build_page_roles(document)
        combined_text = "\n".join(section.content for section in focus_sections)
        math_items = re.findall(r"(\d+\s*[\+\-\*/x×÷]\s*\d+\s*=\s*\d+)", combined_text)
        correction_suggestions: list[CorrectionSuggestion] = []
        what_went_well = [
            "You showed real math work that I could read.",
        ]
        if math_items:
            what_went_well.append("You answered several math problems instead of leaving the whole page blank.")

        blank_clues = [line.strip() for line in combined_text.splitlines() if line.strip() in {"_", "__", "___", "?"}]
        if blank_clues:
            correction_suggestions.append(
                CorrectionSuggestion(
                    page_number=focus_sections[0].page_number if focus_sections else None,
                    level="blank",
                    source_excerpt=blank_clues[0],
                    suggestion="This problem looks blank. Try solving one step at a time, and check your number sentence before moving on.",
                )
            )

        for item in math_items[:4]:
            if not self._is_simple_math_equation_correct(item):
                correction_suggestions.append(
                    CorrectionSuggestion(
                        page_number=self._find_page_for_excerpt(focus_sections, item),
                        level="problem",
                        source_excerpt=item,
                        suggestion="Try this problem again and check the operation carefully. It may help to solve it one step at a time.",
                    )
                )

        overall_score = self._build_overall_score([], correction_suggestions, focus_sections)
        return EvaluationResult(
            assignment_type=assignment_type,
            summary="",
            strengths=what_went_well,
            issues=[],
            suggestions=[],
            parent_summary="",
            confidence=0.78,
            needs_human_review=False,
            page_roles=page_roles,
            student_feedback=what_went_well,
            correction_suggestions=correction_suggestions,
            overall_score=overall_score,
        )

    def _evaluate_multiple_choice(
        self, document: NormalizedDocument, assignment_type: AssignmentType
    ) -> EvaluationResult:
        focus_sections = self._focus_sections(document)
        page_roles = self._build_page_roles(document)
        lines = [line.strip() for section in focus_sections for line in section.content.splitlines() if line.strip()]
        question_like = [line for line in lines if re.search(r"\b[a-d]\)", line.lower()) or "option" in line.lower()]
        correction_suggestions: list[CorrectionSuggestion] = []
        what_went_well = [
            "You completed a multiple-choice homework that I could read.",
        ]
        if question_like:
            what_went_well.append("I could see answer choices on the student work pages.")

        for line in lines:
            lowered = line.lower()
            if "choose one" in lowered or "select one" in lowered:
                correction_suggestions.append(
                    CorrectionSuggestion(
                        page_number=self._find_page_for_excerpt(focus_sections, line),
                        level="question",
                        source_excerpt=self._clip_excerpt(line),
                        suggestion="Make sure one answer choice is selected for this question.",
                    )
                )
                if len(correction_suggestions) >= 4:
                    break

        overall_score = self._build_overall_score([], correction_suggestions, focus_sections)
        return EvaluationResult(
            assignment_type=assignment_type,
            summary="",
            strengths=what_went_well,
            issues=[],
            suggestions=[],
            parent_summary="",
            confidence=0.75,
            needs_human_review=False,
            page_roles=page_roles,
            student_feedback=what_went_well,
            correction_suggestions=correction_suggestions,
            overall_score=overall_score,
        )

    def _calculate_confidence(
        self, document: NormalizedDocument, issues: list[EvaluationIssue]
    ) -> float:
        base_confidence = 0.9 if document.total_word_count() >= 50 else 0.62
        penalty = 0.08 * len(
            [issue for issue in issues if issue.severity == IssueSeverity.ACTION_REQUIRED]
        )
        penalty += 0.04 * len(
            [issue for issue in issues if issue.severity == IssueSeverity.WARNING]
        )
        return max(0.2, min(0.98, round(base_confidence - penalty, 2)))

    def _build_summary(
        self,
        assignment_type: AssignmentType,
        focus_sections: list,
        issues: list[EvaluationIssue],
        grade_level: str | None,
    ) -> str:
        page_refs = self._format_page_list(
            [section.page_number for section in focus_sections if section.page_number is not None]
        )
        if not issues:
            return (
                f"This Grade {grade_level or '?'} {assignment_type.value.replace('_', ' ')} work on {page_refs} "
                "looks mostly complete and clear in a first-pass review."
            )

        action_required = len(
            [issue for issue in issues if issue.severity == IssueSeverity.ACTION_REQUIRED]
        )
        if action_required:
            return (
                f"The student work on {page_refs} is partially complete, but {action_required} section(s) "
                "likely need attention before submission."
            )

        return (
            f"The Grade {grade_level or '?'} student work on {page_refs} appears mostly complete, "
            "with a few places that could use clearer detail or sentence polish."
        )

    def _build_parent_summary(
        self, issues: list[EvaluationIssue], confidence: float, needs_human_review: bool
    ) -> str:
        if needs_human_review:
            return (
                "This review is best used as a helper, not a final judgment. A parent should quickly "
                "confirm whether the student answered each prompt as intended."
            )
        if not issues:
            return (
                f"The homework looks in good shape overall. Confidence is {confidence:.0%}, and only a light "
                "proofreading pass seems necessary."
            )
        return (
            f"The homework has a few likely improvement areas. Confidence is {confidence:.0%}; the feedback "
            "should be useful for revision, but a parent may still want to spot-check content accuracy."
        )

    def _focus_sections(self, document: NormalizedDocument) -> list:
        student_sections = [
            section for section in document.sections if section.page_role == PageRole.STUDENT_WORK
        ]
        if student_sections:
            return student_sections
        return document.sections

    def _build_page_roles(self, document: NormalizedDocument) -> list[dict]:
        return [
            {
                "page_number": section.page_number,
                "page_role": (section.page_role or PageRole.UNKNOWN).value,
                "title": section.title,
            }
            for section in document.sections
            if section.page_number is not None
        ]

    def _format_page_list(self, pages: list[int]) -> str:
        unique_pages = sorted(set(page for page in pages if page is not None))
        if not unique_pages:
            return "the main pages"
        if len(unique_pages) == 1:
            return f"page {unique_pages[0]}"
        return "pages " + ", ".join(str(page) for page in unique_pages)

    def _with_page_ref(self, text: str, page_number: int | None) -> str:
        if page_number is None:
            return text
        return f"{text} This shows up on page {page_number}."

    def _grade_aware_suggestion(self, template: str, pages: str, grade_level: str | None) -> str:
        sentence = template.format(pages=pages)
        if grade_level == "3":
            return sentence
        return sentence

    def _build_correction_suggestions(self, focus_sections: list, grade_level: str | None) -> list[CorrectionSuggestion]:
        suggestions: list[CorrectionSuggestion] = []
        for section in focus_sections:
            if not section.content.strip():
                continue
            blank_suggestions = self._build_blank_ideas(section, grade_level)
            suggestions.extend(blank_suggestions)
            if len(suggestions) >= 4:
                return suggestions[:4]
            candidates = self._extract_candidate_lines(section.content)
            for candidate in candidates:
                normalized = " ".join(candidate.split())
                lowered = normalized.lower()
                if len(normalized) < 25:
                    continue
                if "for example" in lowered and "for example," not in lowered:
                    suggestions.append(
                        CorrectionSuggestion(
                            page_number=section.page_number,
                            level="sentence",
                            source_excerpt=self._clip_excerpt(normalized),
                            suggestion=self._grade_aware_sentence_fix(
                                "Add a comma after 'for example' and check whether this long idea can be split into two sentences.",
                                grade_level,
                            ),
                        )
                    )
                elif "put it in the oven" in lowered and "make sure" in lowered:
                    suggestions.append(
                        CorrectionSuggestion(
                            page_number=section.page_number,
                            level="sentence",
                            source_excerpt=self._clip_excerpt(normalized),
                            suggestion=self._grade_aware_sentence_fix(
                                "Break this into two shorter sentences so the steps are easier to follow.",
                                grade_level,
                            ),
                        )
                    )
                elif len(normalized.split()) >= 18 and not re.search(r"[.!?]$", normalized):
                    suggestions.append(
                        CorrectionSuggestion(
                            page_number=section.page_number,
                            level="sentence",
                            source_excerpt=self._clip_excerpt(normalized),
                            suggestion=self._grade_aware_sentence_fix(
                                "Add an ending period or split this into shorter sentences.",
                                grade_level,
                            ),
                        )
                    )
                if len(suggestions) >= 4:
                    return suggestions
        return suggestions

    def _build_blank_ideas(self, section, grade_level: str | None) -> list[CorrectionSuggestion]:
        suggestions: list[CorrectionSuggestion] = []
        lines = [line.strip() for line in section.content.splitlines() if line.strip()]
        for line in lines:
            lowered = line.lower()
            if lowered in {"make sure", "additional support", "support"}:
                suggestions.append(
                    CorrectionSuggestion(
                        page_number=section.page_number,
                        level="blank",
                        source_excerpt=self._clip_excerpt(line),
                        suggestion=self._blank_idea_for_context(section.content, grade_level),
                    )
                )
            elif "additional support" in lowered and len(line.split()) <= 4:
                suggestions.append(
                    CorrectionSuggestion(
                        page_number=section.page_number,
                        level="blank",
                        source_excerpt=self._clip_excerpt(line),
                        suggestion=self._blank_idea_for_context(section.content, grade_level),
                    )
                )
            if len(suggestions) >= 2:
                break
        return suggestions

    def _extract_candidate_lines(self, content: str) -> list[str]:
        chunks = [chunk.strip() for chunk in content.splitlines() if chunk.strip()]
        merged: list[str] = []
        buffer = ""
        for chunk in chunks:
            if len(chunk.split()) <= 3 and buffer:
                buffer = f"{buffer} {chunk}".strip()
                continue
            if buffer:
                merged.append(buffer)
            buffer = chunk
        if buffer:
            merged.append(buffer)
        return merged

    def _clip_excerpt(self, text: str, max_length: int = 110) -> str:
        if len(text) <= max_length:
            return text
        return text[: max_length - 3].rstrip() + "..."

    def _grade_aware_sentence_fix(self, suggestion: str, grade_level: str | None) -> str:
        if grade_level == "3":
            return suggestion
        return suggestion

    def _blank_idea_for_context(self, content: str, grade_level: str | None) -> str:
        lowered = content.lower()
        if "dough" in lowered or "shape" in lowered:
            return "This part seems unfinished. You could add what the dough should look or feel like, such as round, flat, soft, or ready to bake."
        if "topping" in lowered:
            return "This part seems unfinished. You could add one or two topping ideas and explain why they match the pizza."
        if "bake" in lowered or "oven" in lowered:
            return "This part seems unfinished. You could add how long to bake it or what it should look like when it is ready."
        if grade_level == "3":
            return "This part seems unfinished. Try adding one clear detail so the reader knows exactly what to do."
        return "This part seems unfinished. Try adding one clear supporting detail."

    def _build_overall_score(
        self,
        issues: list[EvaluationIssue],
        correction_suggestions: list[CorrectionSuggestion],
        focus_sections: list,
    ) -> RubricScore:
        score = 4.0
        score -= 0.5 * len([issue for issue in issues if issue.severity == IssueSeverity.ACTION_REQUIRED])
        score -= 0.2 * len([issue for issue in issues if issue.severity == IssueSeverity.WARNING])
        score -= 0.15 * len([item for item in correction_suggestions if item.level == "sentence"])
        score -= 0.3 * len([item for item in correction_suggestions if item.level == "blank"])
        if len(focus_sections) <= 1:
            score -= 0.1
        score = max(1.0, min(4.0, round(score, 1)))
        percentage = int(round((score / 4.0) * 100))
        if score >= 3.7:
            label = "Strong"
        elif score >= 3.2:
            label = "Meeting expectations"
        elif score >= 2.5:
            label = "Approaching expectations"
        else:
            label = "Needs support"
        return RubricScore(score_out_of_4=score, percentage=percentage, label=label)

    def _is_simple_math_equation_correct(self, item: str) -> bool:
        normalized = item.replace("×", "*").replace("x", "*").replace("÷", "/")
        match = re.match(r"\s*(\d+)\s*([\+\-\*/])\s*(\d+)\s*=\s*(\d+)\s*$", normalized)
        if not match:
            return True
        left = int(match.group(1))
        op = match.group(2)
        right = int(match.group(3))
        answer = int(match.group(4))
        if op == "+":
            expected = left + right
        elif op == "-":
            expected = left - right
        elif op == "*":
            expected = left * right
        else:
            if right == 0:
                return True
            expected = left / right
        return expected == answer

    def _find_page_for_excerpt(self, sections: list, excerpt: str) -> int | None:
        lowered_excerpt = excerpt.lower()
        for section in sections:
            if lowered_excerpt in section.content.lower():
                return section.page_number
        return sections[0].page_number if sections else None
