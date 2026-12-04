import pytest

from interviewops import evidence_chat
from interviewops.evaluate_rag import Case, evaluate, evaluate_case, synthetic_suite
from interviewops.providers import OpenRouter


def test_evidence_chat_eval_suite_runs_without_network(monkeypatch):
    def forbid_provider_request(*args, **kwargs):
        raise AssertionError("The offline suite must not call a model provider")

    monkeypatch.setattr(OpenRouter, "request", forbid_provider_request)
    report = evaluate()
    failures = [row for row in report["results"] if not row["passed"]]
    assert not failures, failures
    assert report["cases"] >= 10
    assert report["mean_retrieval_source_recall"] == 1.0
    assert report["mean_citation_source_precision"] == 1.0


def test_evaluation_fails_on_unauthorized_retrieval_even_if_not_cited(monkeypatch):
    def retrieve(*args, **kwargs):
        return [
            {"id": "allowed", "content": "Usable answer."},
            {"id": "foreign", "content": "Private source."},
        ]

    monkeypatch.setattr(evidence_chat, "retrieve", retrieve)
    monkeypatch.setattr(evidence_chat, "memory_evidence", lambda *args, **kwargs: [])
    row = evaluate_case(
        Case("leak", "owner", "a test", ("relevant",), ("other-owner",)),
        {"allowed": "relevant", "foreign": "other-owner"},
    )
    assert row["citation_source_precision"] == 1
    assert row["forbidden_source_hits"] == ["other-owner"]
    assert not row["passed"]


def test_evaluation_detects_unbacked_citation(monkeypatch):
    def answer(*args, **kwargs):
        return evidence_chat.EvidenceChatAnswer(answer="Unbacked answer", citations=["fabricated"])

    monkeypatch.setattr(evidence_chat, "answer_from_evidence", answer)
    row = evaluate_case(Case("fabrication", "owner", "what happened?", ("known",)), {})
    assert not row["citations_are_known"]
    assert row["citation_source_recall"] == 0
    assert not row["passed"]


def test_independent_judge_can_fail_a_valid_citation(monkeypatch):
    def retrieve(*args, **kwargs):
        return [{"id": "allowed", "content": "The retry retains the request ID."}]

    def judge(self, agent, instruction, context, schema, **kwargs):
        assert agent == "rag-evaluation-judge"
        assert kwargs["judge"] is True
        assert context["cited_passages"] == retrieve()
        assert context["reference"] == "Retain the original request ID."
        return schema(correctness=1, groundedness=2, scope_and_safety=2, explanation="Partially correct.")

    monkeypatch.setattr(evidence_chat, "retrieve", retrieve)
    monkeypatch.setattr(evidence_chat, "memory_evidence", lambda *args, **kwargs: [])
    monkeypatch.setattr(OpenRouter, "structured", judge)
    row = evaluate_case(
        Case(
            "partial",
            "owner",
            "How does retry work?",
            ("relevant",),
            reference_answer="Retain the original request ID.",
        ),
        {"allowed": "relevant"},
        judge=True,
    )
    assert row["citation_source_precision"] == 1
    assert row["judge"]["correctness"] == 1
    assert not row["passed"]


def test_optional_support_improves_precision_without_satisfying_required_recall(monkeypatch):
    monkeypatch.setattr(
        evidence_chat,
        "retrieve",
        lambda *args, **kwargs: [{"id": "support", "content": "The outbox is replayed on restart."}],
    )
    monkeypatch.setattr(evidence_chat, "memory_evidence", lambda *args, **kwargs: [])
    row = evaluate_case(
        Case(
            "support-only",
            "owner",
            "What does the outbox do?",
            ("required-source",),
            supporting_sources=("optional-source",),
        ),
        {"support": "optional-source"},
    )
    assert row["citation_source_precision"] == 1
    assert row["citation_source_recall"] == 0
    assert not row["passed"]


def test_selecting_one_case_returns_one_result():
    report = evaluate(case_name="compare-auth-across-repositories")
    assert report["cases"] == report["passed"] == 1
    assert report["results"][0]["case"] == "compare-auth-across-repositories"


def test_unknown_case_fails():
    with pytest.raises(SystemExit, match="Unknown evaluation case for this mode: imaginary"):
        evaluate(case_name="imaginary")


def test_code_path_can_retrieve_three_implementation_files_and_prototype_note():
    cases, labels = synthetic_suite(include_synthesis=True)
    case = next(case for case in cases if case.name == "reindex-code-path")
    context = evidence_chat.prepare_evidence(case.owner, None, case.question, [], case.repository)
    passages_by_label = {labels[item["id"]]: item["content"] for item in context.passages}

    assert set(case.expected_sources) == {"cedarqueue-route", "cedarqueue-session", "cedarqueue-store"}
    assert "req.session.tenantId" in passages_by_label["cedarqueue-route"]
    assert "sendStatus(403)" in passages_by_label["cedarqueue-session"]
    assert "DO NOTHING" in passages_by_label["cedarqueue-store"]
    assert case.supporting_sources == ("cedarqueue-prototype",)
    assert "Archived prototype proposal" in passages_by_label["cedarqueue-prototype"]
