
import unittest

from pydantic import ValidationError

from career_intelligence.contracts import (
    DocumentChunk,
    SourceDocument,
    SourceEvidence,
    JobSkill,
    JobIntelligence,
    JobExperienceRequirement,
    ResumeActivity,
    ResumeSkill,
    ResumeFact,
    ResumeIntelligence,
)


class TestCareerIntelligenceContracts(unittest.TestCase):

    def setUp(self):
        self.text = "SQL is required."

        self.chunk = DocumentChunk(
            document_id="jd-v1",
            chunk_id="chunk-01",
            section="skills",
            text=self.text,
            start_pos=0,
            end_pos=len(self.text)
        )

        self.document = SourceDocument(
            document_id="jd-v1",
            document_type="job_description",
            text=self.text,
            chunks=[self.chunk]
        )

        self.evidence = SourceEvidence(
            document_id="jd-v1",
            chunk_id="chunk-01",
            quote="SQL",
            start_pos=0,
            end_pos=3
        )

    def test_valid_evidence(self):
        self.document.validate_evidence(self.evidence)

    def test_fabricated_evidence(self):
        evidence = SourceEvidence(
            document_id="jd-v1",
            chunk_id="chunk-01",
            quote="AWS",
            start_pos=0,
            end_pos=3
        )

        with self.assertRaises(ValueError):
            self.document.validate_evidence(evidence)

    def test_invalid_chunk_offsets(self):
        with self.assertRaises(ValidationError):
            DocumentChunk(
                document_id="jd-v1",
                chunk_id="chunk-01",
                section="skills",
                text="SQL",
                start_pos=0,
                end_pos=10
            )

    def test_duplicate_chunks(self):
        with self.assertRaises(ValidationError):
            SourceDocument(
                document_id="jd-v1",
                document_type="job_description",
                text=self.text,
                chunks=[self.chunk, self.chunk]
            )

    def test_invalid_requirement_level(self):
        with self.assertRaises(ValidationError):
            JobSkill(
                name="SQL",
                requirement_level="invalid",
                evidence=[self.evidence]
            )

    def test_negative_experience(self):
        with self.assertRaises(ValidationError):
            JobSkill(
                name="SQL",
                minimum_experience_months=-12,
                evidence=[self.evidence]
            )

    def test_invalid_experience_range(self):
        with self.assertRaises(ValidationError):
            JobExperienceRequirement(
                scope="overall",
                minimum_months=60,
                maximum_months=36,
                evidence=[self.evidence]
            )

    def test_valid_job_intelligence(self):
        job = JobIntelligence(
            job_id="job-01",
            job_title="Data Analyst",
            document=self.document,
            skills=[
                JobSkill(
                    name="SQL",
                    requirement_level="required",
                    evidence=[self.evidence]
                )
            ],
            requirements=[],
            experience_requirements=[],
            extraction_version="v1"
        )

        self.assertEqual(job.skills[0].name, "SQL")

    def test_valid_partial_dates(self):
        for value in (
            "2025",
            "2025-02",
            "2025-02-10",
            "2024-02-29",
            None
        ):
            with self.subTest(value=value):
                activity = ResumeActivity(
                    activity_id="activity-01",
                    activity_type="employment",
                    title="Engineer",
                    start_date=value,
                    evidence=[self.evidence]
                )

                self.assertEqual(activity.start_date, value)

    def test_invalid_dates(self):
        for value in (
            "2025-13",
            "2025-02-29",
            "2025-04-31"
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    ResumeActivity(
                        activity_id="activity-01",
                        activity_type="employment",
                        title="Engineer",
                        start_date=value,
                        evidence=[self.evidence]
                    )

    def test_invalid_date_order(self):
        with self.assertRaises(ValidationError):
            ResumeActivity(
                activity_id="activity-01",
                activity_type="employment",
                title="Engineer",
                start_date="2025-06",
                end_date="2025-02",
                evidence=[self.evidence]
            )

    def test_unknown_duration_with_months(self):
        with self.assertRaises(ValidationError):
            ResumeSkill(
                name="SQL",
                experience_months=24,
                duration_source="unknown",
                evidence=[self.evidence]
            )

    def make_resume(self, activity_ids):
        text = "Engineer using SQL. B.Tech."

        chunk = DocumentChunk(
            document_id="resume-v1",
            chunk_id="chunk-01",
            section="full_resume",
            text=text,
            start_pos=0,
            end_pos=len(text)
        )

        document = SourceDocument(
            document_id="resume-v1",
            document_type="resume",
            text=text,
            chunks=[chunk]
        )

        def evidence_for(quote):
            start = text.index(quote)

            return SourceEvidence(
                document_id="resume-v1",
                chunk_id="chunk-01",
                quote=quote,
                start_pos=start,
                end_pos=start + len(quote)
            )

        return ResumeIntelligence(
            resume_version="v1",
            document=document,
            activities=[
                ResumeActivity(
                    activity_id="activity-01",
                    activity_type="employment",
                    title="Engineer",
                    evidence=[evidence_for("Engineer")]
                )
            ],
            skills=[
                ResumeSkill(
                    name="SQL",
                    activity_ids=activity_ids,
                    evidence=[evidence_for("SQL")]
                )
            ],
            facts=[
                ResumeFact(
                    name="B.Tech",
                    category="education",
                    evidence=[evidence_for("B.Tech")]
                )
            ],
            extraction_version="v1"
        )

    def test_valid_resume_intelligence(self):
        resume = self.make_resume(["activity-01"])

        self.assertEqual(len(resume.skills), 1)
        self.assertEqual(len(resume.activities), 1)
        self.assertEqual(len(resume.facts), 1)

    def test_unknown_activity_reference(self):
        with self.assertRaises(ValidationError):
            self.make_resume(["activity-99"])


if __name__ == "__main__":
    unittest.main()
