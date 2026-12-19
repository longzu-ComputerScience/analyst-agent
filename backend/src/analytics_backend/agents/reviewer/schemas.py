"""Structured evidence contract for the UC-06 reviewer."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from analytics_backend.schemas.uc03 import ChartChoice


ReviewCategory = Literal["join_fanout", "missing_filter", "wrong_metric", "time_range", "unsupported_claim", "other"]
ReviewVerdict = Literal["approve", "request_changes"]
ReviewSource = Literal["llm_and_rules", "rules_only", "unavailable"]


class ReviewFinding(BaseModel):
    category: ReviewCategory
    severity: Literal["error", "warning"] = "error"
    repair_target: Literal["sql", "answer"] = "sql"
    evidence: str = Field(min_length=8, max_length=500)
    suggestion: str = Field(min_length=5, max_length=400)


class ReviewReport(BaseModel):
    verdict: ReviewVerdict
    summary: str = Field(min_length=5, max_length=500)
    findings: list[ReviewFinding] = Field(default_factory=list, max_length=8)
    source: ReviewSource = "llm_and_rules"

    @model_validator(mode="after")
    def consistency(self):
        if self.verdict == "approve" and any(f.severity == "error" for f in self.findings):
            raise ValueError("Cannot approve with blocking findings")
        if self.verdict == "request_changes" and not self.findings:
            raise ValueError("Rejection requires an evidence-bearing finding")
        return self

    def presentation(self):
        """Frontend's existing RunResult.review_report contract."""
        return {
            "status": "approved" if self.verdict == "approve" else "changes_requested",
            "verdict": self.verdict,
            "summary": self.summary,
            "checks": [
                {"name": f.category, "passed": f.severity != "error", "detail": f.evidence}
                for f in self.findings
            ],
            "findings": [f.model_dump() for f in self.findings],
            "source": self.source,
        }


class ChartReviewReport(ReviewReport):
    replacement: ChartChoice | None = None
