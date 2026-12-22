from career_intelligence.job_review import render_report


def test_report_labels_advisory_outcomes_and_escapes_supplied_text():
    report = {
        "job_id": "job <1>",
        "reviews": [
            {
                "id": "R001",
                "requirement": "Write <specs>",
                "status": "accepted",
                "result": "partial",
                "explanation": "<script>untrusted text</script>",
                "job_evidence": {"quote": "Write specs & review them."},
                "sources": {
                    "S004": {"evidence": {"quote": "Defined API requirements."}},
                    "S005": {"evidence": {"quote": "Built an app."}},
                },
                "cited_ids": ["S004"],
            },
            {
                "id": "R002",
                "requirement": "Two years of experience",
                "status": "deferred_duration",
                "job_evidence": {"quote": "Two years of experience"},
            },
            {
                "id": "R003",
                "requirement": "Ship prototypes",
                "status": "invalid_citation",
                "job_evidence": {"quote": "Ship prototypes"},
            },
        ],
    }
    html = render_report(report, "PM & AI")
    assert "PM &amp; AI" in html
    assert "job &lt;1&gt;" in html
    assert "Write &lt;specs&gt;" in html
    assert "<script>untrusted text</script>" not in html
    assert "&lt;script&gt;untrusted text&lt;/script&gt;" in html
    assert "Write specs &amp; review them." in html
    assert 'data-outcome="partial"' in html
    assert 'data-outcome="deferred_duration"' in html
    assert 'data-outcome="unresolved"' in html
    assert "Other retrieved passages (1)" in html
    assert html.index("Defined API requirements.") < html.index("Other retrieved passages")
    assert html.index("Built an app.") > html.index("Other retrieved passages")
    assert "AI verdicts are advisory." in html
