"""Regression tests for semantic validation through the normal extraction API."""

import json
import unittest
from unittest.mock import patch

from career_intelligence.contracts import DocumentChunk, SourceDocument
from career_intelligence.extraction_engine import extract_job


DOMAIN_LINE = (
    "- 3-5 years of relevant experience in healthcare billing, revenue cycle "
    "management, EHR/PMS, healthcare IT, or healthcare software."
)
QUALITATIVE_LINE = "- Significant experience with insurance billing."
COLLABORATION_LINE = "- Work with a billing specialist, engineer, or customer."
PRIOR_ROLE_LINE = "- Experience as a Product Manager or Product Owner."


def job_document():
    text = "\n".join((DOMAIN_LINE, QUALITATIVE_LINE, COLLABORATION_LINE, PRIOR_ROLE_LINE))
    chunk = DocumentChunk(
        document_id="job-1", chunk_id="job-1:section:0001", section="qualifications",
        text=text, start_pos=0, end_pos=len(text),
    )
    return SourceDocument(
        document_id="job-1", document_type="job_description", text=text, chunks=[chunk],
    )


def source_ids(payload):
    user_content = payload["messages"][1]["content"]
    groups = json.loads(user_content.split("\nSOURCE BLOCKS:\n", 1)[1])
    return [identifier for group in groups for identifier in group["blocks"]]


def model_response(identifiers):
    experience = [
        {
            "source_id": "S001", "scope": "overall", "level": "required",
            "duration": "3-5 years", "relation": "any_of",
            "subjects": [
                "healthcare billing", "revenue cycle management", "EHR/PMS",
                "healthcare IT", "healthcare software",
            ],
        },
        {
            "source_id": "S002", "scope": "overall", "level": "required",
            "duration": "significant", "relation": "unspecified",
            "subjects": ["insurance billing"],
        },
    ]
    facts = [
        {
            "source_id": "S003", "kind": "role", "level": "required",
            "relation": "any_of", "names": ["billing specialist", "engineer", "customer"],
        },
        {
            "source_id": "S004", "kind": "role", "level": "preferred",
            "relation": "any_of", "names": ["Product Manager", "Product Owner"],
        },
    ]
    raw = {
        "facts": [group for group in facts if group["source_id"] in identifiers],
        "experience": [group for group in experience if group["source_id"] in identifiers],
    }
    return {"done": True, "done_reason": "stop", "message": {"content": json.dumps(raw)}}


class ExtractionEngineSemanticsTest(unittest.TestCase):
    def test_accepted_batch_carries_grounded_semantic_findings(self):
        document = job_document()
        calls = []

        def send(payload):
            calls.append(payload)
            return model_response(source_ids(payload))

        run = extract_job(document, send)
        self.assertTrue(run.structurally_complete)
        self.assertEqual(len(calls), 1)
        accepted, = run.accepted
        findings = {item.original.source_id: item for item in accepted.semantic_findings}
        self.assertEqual(
            {source_id: item.status for source_id, item in findings.items()},
            {
                "S001": "validated_duration", "S002": "qualitative",
                "S003": "needs_review", "S004": "validated_role",
            },
        )
        self.assertEqual(accepted.result.experience[0].scope, "overall")
        rule = findings["S001"].experience_rule
        self.assertIsNotNone(rule)
        self.assertEqual(
            (rule.scope, rule.minimum_months, rule.maximum_months, rule.relation),
            ("domain", 36, 60, "any_of"),
        )
        self.assertEqual(len(rule.subjects), 5)
        for source_id, item in findings.items():
            self.assertEqual(item.evidence, accepted.resolve(source_id))
            document.validate_evidence(item.evidence)

    def test_bad_source_reference_is_rejected_before_semantic_validation(self):
        response = model_response(["S001"])
        raw = json.loads(response["message"]["content"])
        raw["experience"][0]["source_id"] = "S999"
        response["message"]["content"] = json.dumps(raw)
        with patch("career_intelligence.extraction_engine.validate_grouped_result") as validate:
            run = extract_job(job_document(), lambda payload: response)
        self.assertFalse(run.structurally_complete)
        self.assertEqual(run.attempts[0].status, "invalid_reference")
        self.assertEqual(run.accepted, ())
        validate.assert_not_called()

    def test_split_children_keep_findings_under_their_own_request_ids(self):
        calls = []

        def send(payload):
            identifiers = source_ids(payload)
            calls.append(identifiers)
            return {"done_reason": "length"} if len(calls) == 1 else model_response(identifiers)

        run = extract_job(job_document(), send)
        self.assertTrue(run.structurally_complete)
        self.assertEqual(calls, [
            ["S001", "S002", "S003", "S004"], ["S001", "S002"], ["S003", "S004"],
        ])
        self.assertEqual(
            [[item.original.source_id for item in a.semantic_findings] for a in run.accepted],
            [["S001", "S002"], ["S003", "S004"]],
        )
        self.assertEqual(len({accepted.request.request_id for accepted in run.accepted}), 2)


if __name__ == "__main__":
    unittest.main()
