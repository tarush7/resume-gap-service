import unittest

from career_intelligence.contracts import SourceEvidence
from career_intelligence.extraction_transport import ExperienceGroup, FactGroup
from career_intelligence.semantic_validation import validate_experience, validate_prior_role


def evidence(quote):
    return SourceEvidence(
        document_id="job-1", chunk_id="job-1:section:0001",
        quote=quote, start_pos=0, end_pos=len(quote),
    )


def experience(duration, subjects=(), scope="overall", relation="unspecified"):
    return ExperienceGroup(
        source_id="S001", scope=scope, level="required",
        duration=duration, relation=relation, subjects=list(subjects),
    )


def prior_roles(names, relation="unspecified"):
    return FactGroup(
        source_id="S001", kind="role", level="required",
        relation=relation, names=list(names),
    )


class SemanticValidationTest(unittest.TestCase):
    def test_healthcare_years_preserve_the_five_alternatives(self):
        quote = (
            "- 3-5 years of relevant experience in healthcare billing, revenue cycle "
            "management, EHR/PMS, healthcare IT, or healthcare software."
        )
        subjects = [
            "healthcare billing", "revenue cycle management", "EHR/PMS",
            "healthcare IT", "healthcare software",
        ]
        group = experience("3-5 years", subjects, relation="any_of")
        finding = validate_experience(group, evidence(quote))
        self.assertEqual(finding.status, "validated_duration")
        self.assertEqual(finding.original.scope, "overall")
        self.assertEqual(finding.experience_rule.model_dump(), {
            "scope": "domain", "minimum_months": 36, "maximum_months": 60,
            "subjects": subjects, "relation": "any_of",
        })
        self.assertEqual(finding.evidence.quote, quote)

    def test_qualitative_experience_has_no_duration_rule(self):
        quote = "Significant hands-on experience with U.S. healthcare insurance billing."
        finding = validate_experience(experience("significant"), evidence(quote))
        self.assertEqual(finding.status, "qualitative")
        self.assertIsNone(finding.experience_rule)

    def test_explicit_overall_experience_and_role_experience(self):
        cases = [
            ("Candidates must have at least 5 years of total experience.",
             experience("5 years"), "overall", 60),
            ("18 months of experience as a Product Owner.",
             experience("18 months", ["Product Owner"], scope="role"), "role", 18),
        ]
        for quote, group, scope, minimum in cases:
            with self.subTest(quote=quote):
                rule = validate_experience(group, evidence(quote)).experience_rule
                self.assertIsNotNone(rule)
                self.assertEqual(rule.scope, scope)
                self.assertEqual(rule.minimum_months, minimum)
                self.assertIsNone(rule.maximum_months)

    def test_unsupported_durations_and_subjects_are_flagged(self):
        cases = [
            ("- 3-5 years of total experience.", experience("4 years")),
            ("3 years of total experience. 2 years of experience in healthcare IT.",
             experience("3 years")),
            ("You don't need 3 years of experience.", experience("3 years")),
            ("The company has 3 years of experience.", experience("3 years")),
            ("Three years of experience.", experience("experience")),
            ("3 years of experience\nin healthcare IT.", experience("3 years")),
            ("3 years of experience in SQL.", experience("3 years", ["SQL"])),
            ("3 years of experience in healthcare IT or healthcare billing.",
             experience("3 years", ["healthcare IT"])),
        ]
        for quote, group in cases:
            with self.subTest(quote=quote):
                finding = validate_experience(group, evidence(quote))
                self.assertEqual(finding.status, "needs_review")
                self.assertIsNone(finding.experience_rule)

    def test_collaborators_are_flagged(self):
        quote = "Sit with a billing specialist, work with an engineer, and talk to a customer."
        group = prior_roles(["billing specialist", "engineer", "customer"], "all_of")
        finding = validate_prior_role(group, evidence(quote))
        self.assertEqual(finding.status, "needs_review")

    def test_explicit_prior_roles_preserve_alternatives(self):
        group = prior_roles(["Product Manager", "Product Owner"], "any_of")
        supported = evidence(
            "Experience as a Product Manager or Product Owner, preferably with AI workflows."
        )
        self.assertEqual(validate_prior_role(group, supported).status, "validated_role")
        negated = evidence("Experience as a Product Manager or Product Owner is not required.")
        self.assertEqual(validate_prior_role(group, negated).status, "needs_review")


if __name__ == "__main__":
    unittest.main()
