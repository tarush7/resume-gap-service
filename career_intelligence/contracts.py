
"""Shared domain contracts for Ascend Career Intelligence."""
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class DocumentChunk(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    document_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    section: str = Field(min_length=1)
    text: str = Field(min_length=1)

    start_pos: int = Field(ge=0)
    end_pos: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_chunk(self):
        if not self.text.strip():
            raise ValueError("Chunk text cannot be blank")

        if self.end_pos - self.start_pos != len(self.text):
            raise ValueError("Chunk offsets do not match text length")

        return self


class SourceEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    document_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)

    start_pos: int = Field(ge=0)
    end_pos: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_evidence(self):
        if not self.quote.strip():
            raise ValueError("Evidence quote cannot be blank")

        if self.end_pos - self.start_pos != len(self.quote):
            raise ValueError("Evidence offsets do not match quote length")

        return self

    def validate_against(self, chunk: DocumentChunk) -> None:
        if self.document_id != chunk.document_id:
            raise ValueError("Evidence document does not match")

        if self.chunk_id != chunk.chunk_id:
            raise ValueError("Evidence chunk does not match")

        start = self.start_pos - chunk.start_pos
        end = self.end_pos - chunk.start_pos

        if start < 0 or end > len(chunk.text):
            raise ValueError("Evidence is outside chunk boundaries")

        if chunk.text[start:end] != self.quote:
            raise ValueError("Evidence does not match source text")

class ExtractedSkill(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    evidence: list[SourceEvidence] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_skill(self):
        if not self.name.strip():
            raise ValueError("Skill name cannot be blank")

        return self


class JobSkill(ExtractedSkill):
    requirement_level: Literal[
        "required",
        "preferred",
        "unspecified"
    ] = "unspecified"

    minimum_experience_months: int | None = Field(
        default=None,
        ge=0
    )




class ResumeSkill(ExtractedSkill):

    activity_ids: list[str] = Field(default_factory=list)

    experience_months: int | None = Field(
        default=None,
        ge=0
    )

    duration_source: Literal[
        "explicit",
        "dated_activity",
        "overall_experience_proxy",
        "unknown"
    ] = "unknown"

    @model_validator(mode="after")
    def validate_duration(self):

        if self.duration_source == "unknown":
            if self.experience_months is not None:
                raise ValueError(
                    "Unknown duration must have null experience"
                )

        elif self.experience_months is None:
            raise ValueError(
                "Known duration source requires experience months"
            )

        if self.duration_source == "dated_activity":
            if not self.activity_ids:
                raise ValueError(
                    "Dated activity duration requires activity references"
                )

        if len(self.activity_ids) != len(set(self.activity_ids)):
            raise ValueError("Duplicate activity references")

        if any(not item.strip() for item in self.activity_ids):
            raise ValueError("Activity references cannot be blank")

        return self


class SourceDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    document_id: str = Field(min_length=1)
    document_type: Literal["job_description", "resume"]
    text: str = Field(min_length=1)

    chunks: list[DocumentChunk] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_document(self):
        if not self.text.strip():
            raise ValueError("Document text cannot be blank")

        chunk_ids = set()

        for chunk in self.chunks:
            if chunk.document_id != self.document_id:
                raise ValueError("Chunk belongs to another document")

            if chunk.chunk_id in chunk_ids:
                raise ValueError("Duplicate chunk ID")

            chunk_ids.add(chunk.chunk_id)

            if chunk.end_pos > len(self.text):
                raise ValueError("Chunk exceeds document boundaries")

            if self.text[chunk.start_pos:chunk.end_pos] != chunk.text:
                raise ValueError("Chunk does not match original document")

        return self

    def validate_evidence(self, evidence: SourceEvidence) -> None:
        for chunk in self.chunks:
            if chunk.chunk_id == evidence.chunk_id:
                evidence.validate_against(chunk)
                return

        raise ValueError("Evidence references an unknown chunk")

class JobRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)

    category: Literal[
        "responsibility",
        "education",
        "certification",
        "other"
    ]

    requirement_level: Literal[
        "required",
        "preferred",
        "unspecified"
    ] = "unspecified"

    evidence: list[SourceEvidence] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_requirement(self):
        if not self.name.strip():
            raise ValueError("Requirement name cannot be blank")

        return self

class JobExperienceRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    scope: Literal[
        "overall",
        "role",
        "domain",
        "unspecified"
    ]

    subject: str | None = None

    minimum_months: int | None = Field(default=None, ge=0)
    maximum_months: int | None = Field(default=None, ge=0)

    requirement_level: Literal[
        "required",
        "preferred",
        "unspecified"
    ] = "unspecified"

    evidence: list[SourceEvidence] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_experience(self):
        if self.minimum_months is None and self.maximum_months is None:
            raise ValueError("At least one experience bound is required")

        if (
            self.minimum_months is not None
            and self.maximum_months is not None
            and self.maximum_months < self.minimum_months
        ):
            raise ValueError(
                "Maximum experience cannot be less than minimum experience"
            )

        if self.scope in ("role", "domain"):
            if not self.subject or not self.subject.strip():
                raise ValueError("Role or domain experience requires a subject")

        return self

class JobIntelligence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    job_id: str = Field(min_length=1)
    job_title: str = Field(min_length=1)

    document: SourceDocument

    skills: list[JobSkill]
    requirements: list[JobRequirement]
    experience_requirements: list[JobExperienceRequirement]

    extraction_version: str = Field(min_length=1)
    model_name: str | None = None
    prompt_version: str | None = None

    @model_validator(mode="after")
    def validate_intelligence(self):
        if self.document.document_type != "job_description":
            raise ValueError(
                "Job intelligence requires a job description"
            )

        if not self.job_title.strip():
            raise ValueError("Job title cannot be blank")

        for collection in (
            self.skills,
            self.requirements,
            self.experience_requirements
        ):
            for item in collection:
                for evidence in item.evidence:
                    self.document.validate_evidence(evidence)

        return self


class ResumeActivity(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    activity_id: str = Field(min_length=1)
    activity_type: Literal["employment", "project"]

    title: str = Field(min_length=1)
    organization: str | None = None

    start_date: str | None = None
    end_date: str | None = None

    is_current: bool | None = None

    evidence: list[SourceEvidence] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_activity(self):
        if not self.title.strip():
            raise ValueError("Activity title cannot be blank")

        for value in (self.start_date, self.end_date):
            if value is None:
                continue

            suffix = {
                4: "-01-01",
                7: "-01",
                10: ""
            }.get(len(value))

            if suffix is None:
                raise ValueError("Unsupported date format")

            full_date = value + suffix

            parsed = date.fromisoformat(full_date)

            if parsed.isoformat() != full_date:
                raise ValueError("Date must use ISO format")

        if self.is_current is True and self.end_date is not None:
            raise ValueError(
                "Current activity cannot have an end date"
            )

        if self.start_date and self.end_date:
            precision = min(
                len(self.start_date),
                len(self.end_date)
            )

            if self.end_date[:precision] < self.start_date[:precision]:
                raise ValueError(
                    "End date cannot precede start date"
                )

        return self



class ResumeFact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)

    category: Literal[
        "education",
        "certification",
        "achievement",
        "other"
    ]

    activity_id: str | None = None

    evidence: list[SourceEvidence] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_fact(self):
        if not self.name.strip():
            raise ValueError("Resume fact cannot be blank")

        if self.activity_id is not None:
            if not self.activity_id.strip():
                raise ValueError("Activity reference cannot be blank")

        return self

class ResumeIntelligence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    resume_version: str = Field(min_length=1)

    document: SourceDocument

    skills: list[ResumeSkill]
    activities: list[ResumeActivity]
    facts: list[ResumeFact]

    extraction_version: str = Field(min_length=1)
    model_name: str | None = None
    prompt_version: str | None = None

    @model_validator(mode="after")
    def validate_intelligence(self):
        if self.document.document_type != "resume":
            raise ValueError(
                "Resume intelligence requires a resume document"
            )

        activity_ids = set()

        for activity in self.activities:
            if not activity.activity_id.strip():
                raise ValueError("Activity ID cannot be blank")

            if activity.activity_id in activity_ids:
                raise ValueError("Duplicate activity ID")

            activity_ids.add(activity.activity_id)

        for skill in self.skills:
            for activity_id in skill.activity_ids:
                if activity_id not in activity_ids:
                    raise ValueError(
                        f"Unknown skill activity: {activity_id}"
                    )

        for fact in self.facts:
            if fact.activity_id is not None:
                if fact.activity_id not in activity_ids:
                    raise ValueError(
                        f"Unknown fact activity: {fact.activity_id}"
                    )

        for collection in (
            self.skills,
            self.activities,
            self.facts
        ):
            for item in collection:
                for evidence in item.evidence:
                    self.document.validate_evidence(evidence)

        return self
