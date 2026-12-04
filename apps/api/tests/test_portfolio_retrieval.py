from interviewops.db import Candidate, transaction, uid
from interviewops.portfolio_retrieval import discover_project_evidence
from interviewops.retrieval import ingest


def project(owner, repo, path, content, opportunity=None):
    return ingest(
        owner, f"{repo}/{path}", content.encode(), opportunity,
        collection="project-code", source_extra={"repository": repo, "path": path},
    )


def test_portfolio_auth_search_balances_projects_and_explains_missing_matches(client, opportunity):
    owner = client.get("/auth/me").json()["id"]
    other = uid()
    with transaction() as db:
        db.add(Candidate(id=other, name="Other", email="portfolio-other@example.test"))
    first = "engineer/workspace"
    second = "engineer/planner"
    none = "engineer/visualizer"
    private = "engineer/private"
    foreign = "outsider/secret"
    project(owner, first, "api/auth.py", "The old implementation used Auth0 and JWT.")
    project(owner, first, "api/auth.py", "OAuth callback exchanges Google credentials and sets a cookie.")
    project(owner, first, "docs/security.md", "Authentication validates Google tokens before issuing the session.")
    project(owner, second, "app/api/session.ts", "Use Clerk middleware to protect signed-in users.")
    project(owner, none, "README.md", "Rasterizes a convex mesh into a local PNG.")
    project(owner, private, "service/auth.py", "Firebase/Auth guards all requests.", opportunity["id"])
    project(other, foreign, "src/auth.py", "Firebase/Auth guards all requests.")

    question = "Which auth did I use in all my projects?"
    evidence, coverage = discover_project_evidence(owner, None, question, question)
    assert coverage == {
        "repositories_considered": 3,
        "considered_repositories": sorted([first, second, none]),
        "repositories_searched": 3,
        "matched_repository_count": 2,
        "matched_repositories": coverage["matched_repositories"],
        "unmatched_repositories": [none],
        "repositories_in_context": coverage["repositories_in_context"],
        "is_portfolio_question": True,
        "truncated": False,
        "named_repository": None,
    }
    assert set(coverage["matched_repositories"]) == {first, second}
    assert set(coverage["repositories_in_context"]) == {first, second}
    assert {item["source"]["repository"] for item in evidence[:2]} == {first, second}
    assert all("old implementation" not in item["content"] for item in evidence)
    assert any("Clerk" in item["content"] for item in evidence)

    _, own_scope = discover_project_evidence(owner, opportunity["id"], question, question)
    assert private in own_scope["repositories_in_context"]
    assert foreign not in own_scope["repositories_in_context"]


def test_named_project_uses_implementation_and_overview(client):
    owner = client.get("/auth/me").json()["id"]
    chosen = "engineer/semantic-workbench"
    project(owner, chosen, "README.md", "Repository overview describes indexing and response generation.")
    project(owner, chosen, "server/retrieval.py", "The reranker fuses lexical hits with vector neighbors.")
    project(owner, "engineer/notes", "search.py", "The reranker calls a private model to summarize other notes.")

    question = "Explain the reranker in Semantic Workbench"
    evidence, coverage = discover_project_evidence(owner, None, question, question)

    assert coverage["named_repository"] == chosen
    assert coverage["repositories_considered"] == 1
    assert [item["source"]["path"] for item in evidence] == ["server/retrieval.py", "README.md"]


def test_portfolio_coverage_does_not_imply_all_matching_repos_were_supplied(client, monkeypatch):
    from interviewops import portfolio_retrieval

    owner = client.get("/auth/me").json()["id"]
    monkeypatch.setattr(portfolio_retrieval, "MAX_PORTFOLIO_PASSAGES", 1)
    for repo in ["engineer/a", "engineer/b"]:
        project(owner, repo, "auth.py", "OAuth handles login.")

    question = "Which auth did I use across projects?"
    evidence, coverage = discover_project_evidence(owner, None, question, question)

    assert len(evidence) == 1
    assert coverage["matched_repository_count"] == 2
    assert len(coverage["repositories_in_context"]) == 1
    assert coverage["truncated"]


def test_ordinary_project_question_does_not_switch_to_portfolio_mode(client):
    owner = client.get("/auth/me").json()["id"]
    project(owner, "engineer/app", "README.md", "The retention design decision uses a seven-day timer.")

    question = "Which design decision in my projects should I explain?"
    _, coverage = discover_project_evidence(owner, None, question, question)

    assert not coverage["is_portfolio_question"]
    assert coverage["named_repository"] is None


def test_portfolio_auth_ranks_implementation_before_a_deployment_proposal(client):
    owner = client.get("/auth/me").json()["id"]
    repo = "engineer/portal"
    for index in range(4):
        project(
            owner, repo, f"docs/research/alternative-{index}.md",
            "Proposal: authentication via OAuth, JWT, Auth0, Supabase.Auth or Clerk.",
        )
    source = "src/security/ApiJwtFilter.java"
    project(owner, repo, source, "class ApiJwtFilter { Token authenticate() { return validate(); } }")
    question = "Which authentication did I use across all my projects?"

    evidence, _ = discover_project_evidence(owner, None, question, question)
    assert evidence[0]["source"]["path"] == source
