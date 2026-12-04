"""Discover relevant GitHub evidence across a candidate's indexed repositories."""

import re
from functools import reduce
from operator import add
from pathlib import PurePosixPath

from langsmith import traceable
from sqlalchemy import case, func, or_, select

from .db import Chunk, Record, transaction
from .retrieval import COMMON_QUERY_WORDS, terms

MAX_PORTFOLIO_PASSAGES = 16
MAX_PROJECT_PASSAGES = 10
MAX_COVERAGE_NAMES = 16
GENERIC_PROJECT_NAMES = {"api", "app", "auth", "backend", "client", "demo", "docs", "frontend", "server", "web"}

GENERIC_TERMS = COMMON_QUERY_WORDS | {
    "across", "all", "any", "can", "codebase", "codebases", "compare", "describe", "different",
    "each", "else", "every", "explain", "give", "github", "implemented", "list", "me", "mine",
    "my", "our", "please", "portfolio", "project", "projects", "repo", "repos", "repositories",
    "repository", "should", "show", "summarize", "tell", "them", "these", "those", "used", "using",
    "want", "work", "works", "would", "mechanism", "mechanisms", "cite", "implementation",
    "indexed", "inconclusive", "evidence", "identify", "verify", "wherever",
}
AUTH_TERMS = {
    "auth", "authentication", "authorization", "oauth", "oauth2", "oidc", "login", "jwt", "sso",
    "signin", "signup", "authenticate", "auth0", "nextauth", "clerk",
}
AUTH_EVIDENCE = (
    "authenticate", "authentication", "authorization", "oauth", "oidc", "jwt", "nextauth",
    "getauth(", "clerk", "auth0", "supabase.auth", "firebase/auth", "cognito", "passport",
    "set-cookie", "sessioncookie", "bcrypt", "verifytoken",
)
PROJECT_FILES = ("readme", "architecture", "package.json", "pyproject.toml", "dockerfile", "compose.")
IMPLEMENTATION_EXTENSIONS = (
    ".py", ".java", ".kt", ".kts", ".go", ".rs", ".js", ".jsx", ".ts", ".tsx",
    ".mjs", ".cjs", ".cs", ".rb", ".php", ".swift", ".scala", ".vue", ".svelte", ".sql",
)
SYMBOL = re.compile(r"\b(?:[A-Z][a-z][a-zA-Z0-9]*[A-Z][a-zA-Z0-9]*|[a-z][a-z0-9]+[A-Z][a-zA-Z0-9]+)\b")
PORTFOLIO = re.compile(
    r"\b(?:all|across|which of|compare|between|any of|among)\b.{0,48}"
    r"\b(?:projects|repos(?:itories)?|codebases|portfolio)\b"
    r"|\b(?:each|every)\s+(?:of\s+)?(?:(?:my|our|the)\s+)?"
    r"(?:projects?|repos?|repositor(?:y|ies)|codebases?)\b",
    re.IGNORECASE,
)


def requested_repository(question, repositories):
    """Accept a literal full slug or a unique project name mentioned as a whole term."""
    text = question.lower()
    matches = [
        repo for repo in repositories
        if re.search(rf"(?:github\.com/|(?<![\w./-])){re.escape(repo)}(?![\w.-])", text)
    ]
    if not matches:
        matches = [
            repo for repo in repositories
            if len(repo.rsplit("/", 1)[-1]) >= 3 and repo.rsplit("/", 1)[-1] not in GENERIC_PROJECT_NAMES
            and re.search(
                r"(?<![\w./-])" + r"[\s_-]+".join(
                    re.escape(part) for part in re.split("[-_]+", repo.rsplit("/", 1)[-1])
                ) + r"(?![\w.-])",
                text,
            )
        ]
    return matches[0] if len(matches) == 1 else None


def query_score(question, query, path, content, named_repository):
    words = (terms(question) | terms(query)) - GENERIC_TERMS
    if named_repository:
        words -= terms(named_repository)
    paths = list(dict.fromkeys(re.findall(
        r"[\w./-]+\.[a-z][a-z0-9]{0,9}\b", f"{question} {query}".lower()
    )))[:4]
    scores = [
        case((path.endswith(filename, autoescape=True), 22), else_=0) for filename in paths
    ]

    auth_query = bool(words & AUTH_TERMS)
    if auth_query:
        # Require positive authentication cues for this topic. Generic words in the question
        # should not produce matches for repositories without auth-related files.
        words = set()
        auth_matches = [case((content.contains(value, autoescape=True), 3), else_=0) for value in AUTH_EVIDENCE]
        auth_path = or_(*(path.contains(value, autoescape=True) for value in (
            "auth.", "/auth/", "/security/", "authfilter", "authutil", "authcontroller", "login.", "signin.",
        )))
        scores.extend(auth_matches)
        scores.append(case((auth_path, 12), else_=0))
        scores.append(case((
            or_(auth_path, sum(auth_matches) > 0)
            & or_(*(path.endswith(ext, autoescape=True) for ext in IMPLEMENTATION_EXTENSIONS))
            & ~path.contains("/integrations/", autoescape=True),
            25,
        ), else_=0))
        # Architecture describes the deployment boundary. Keep it near any tentative auth proposal.
        scores.append(case((path.contains("architecture", autoescape=True) & content.contains("single-user"), 13), else_=0))
        # Short "auth" alone matches author/authority and produces misleading coverage.
        scores.append(case((content.contains("auth middleware", autoescape=True), 4), else_=0))

    for word in sorted(words, key=lambda item: (-len(item), item))[:10]:
        if len(word) < 3:
            continue
        scores.append(case((path.contains(word, autoescape=True), 5), else_=0))
        scores.append(case((content.contains(word, autoescape=True), 2), else_=0))

    if named_repository:
        overview = or_(*(path.contains(marker, autoescape=True) for marker in PROJECT_FILES))
        # Keep implementation hits ahead of overview files. README/config passages provide a baseline
        # when the request names the project without naming a subsystem.
        scores.append(case((overview, 1), else_=0))
        if not paths and not words and not auth_query:
            scores.append(case((path.is_not(None), 1), else_=0))

    return reduce(add, scores) if scores else None


def repository_scope(owner, opportunity_id):
    return (
        Chunk.owner_id == owner,
        Record.owner_id == owner,
        Record.kind == "document",
        Record.data["active"].as_boolean().is_(True),
        or_(Chunk.opportunity_id == opportunity_id, Chunk.opportunity_id.is_(None)),
        or_(Record.opportunity_id == opportunity_id, Record.opportunity_id.is_(None)),
    )


def requested_symbols(question, repository):
    repo_name = re.sub(r"[^a-z0-9]", "", repository.rsplit("/", 1)[-1].lower())
    return [
        symbol for symbol in dict.fromkeys(SYMBOL.findall(question))
        if symbol.lower() != repo_name
    ][:6]


@traceable(name="repository_symbol_lookup", run_type="retriever")
def lookup_code_symbols(owner, opportunity_id, repository, symbols):
    """Find exact, scoped source references, preferring chunks with a definition."""
    path = func.lower(Chunk.source["path"].as_string())
    scope = (
        *repository_scope(owner, opportunity_id),
        func.lower(Chunk.source["repository"].as_string()) == repository.lower(),
        or_(*(path.endswith(ext, autoescape=True) for ext in IMPLEMENTATION_EXTENSIONS)),
    )
    hits = {}
    with transaction() as db:
        for symbol in symbols:
            name = symbol.lower()
            file_names = [name + ext for ext in IMPLEMENTATION_EXTENSIONS]
            same_file = or_(path.in_(file_names), *(path.endswith("/" + f, autoescape=True) for f in file_names))
            candidates = db.scalars(
                select(Chunk).join(Record, Record.id == Chunk.document_id)
                .where(*scope, or_(same_file, Chunk.content.contains(symbol, autoescape=True)))
                .order_by(case((same_file, 0), else_=1), Chunk.document_id, Chunk.id).limit(32)
            )
            word = re.compile(rf"\b{re.escape(symbol)}\b")
            definition = re.compile(rf"\b(?:class|interface|struct|enum|record|trait|object|def|function|type|const)\s+{re.escape(symbol)}\b")
            ranked = []
            for item in candidates:
                candidate_path = item.source["path"]
                if not word.search(item.content):
                    continue
                rank = (
                    bool(definition.search(item.content)),
                    PurePosixPath(candidate_path).stem.lower() == name,
                    len(word.findall(item.content)),
                )
                ranked.append((rank, item))
            if ranked:
                _, best = max(ranked, key=lambda pair: pair[0])
                hits[symbol] = {
                    "id": best.id, "content": best.content, "source": best.source, "collection": best.collection,
                }
    return hits


@traceable(name="portfolio_code_discovery", run_type="retriever")
def discover_project_evidence(owner, opportunity_id, question, query, *, repository=None):
    """Rank distinct files per repository in one scoped database search, with no model calls."""
    repo_name = func.lower(Chunk.source["repository"].as_string())
    path = func.lower(Chunk.source["path"].as_string())
    content = func.lower(Chunk.content)
    scope = (
        *repository_scope(owner, opportunity_id),
        repo_name.is_not(None),
        repo_name != "",
    )
    if repository:
        scope += (repo_name == repository.lower(),)
    comparison = bool(PORTFOLIO.search(question) or PORTFOLIO.search(query)) and not repository
    with transaction() as db:
        repos = list(db.scalars(
            select(repo_name).join(Record, Record.id == Chunk.document_id)
            .where(*scope).distinct().order_by(repo_name)
        ))
        named = repository.lower() if repository else None
        if not named and not comparison:
            named = requested_repository(question, repos) or requested_repository(query, repos)
        if named:
            scope += (repo_name == named,)
            repos = [repo for repo in repos if repo == named]
        coverage = {
            "repositories_considered": len(repos),
            "considered_repositories": repos[:MAX_COVERAGE_NAMES],
            "repositories_searched": 0,
            "matched_repository_count": 0,
            "matched_repositories": [],
            "unmatched_repositories": [],
            "repositories_in_context": [],
            "is_portfolio_question": comparison,
            "truncated": False,
            "named_repository": named,
        }
        score = query_score(question, query, path, content, named)
        if not repos or score is None:
            return [], coverage

        ranked = (
            select(
                Chunk.id.label("id"), repo_name.label("repository"),
                func.coalesce(path, Chunk.document_id).label("path"), score.label("score"),
            )
            .join(Record, Record.id == Chunk.document_id)
            .where(*scope)
        ).subquery()
        positive = select(ranked).where(ranked.c.score > 0).subquery()
        repo_scores = (
            select(positive.c.repository, func.max(positive.c.score).label("top_score"))
            .group_by(positive.c.repository)
        ).subquery()
        matched = list(db.scalars(
            select(repo_scores.c.repository)
            .order_by(repo_scores.c.top_score.desc(), repo_scores.c.repository)
        ))
        coverage["repositories_searched"] = len(repos)
        coverage["matched_repository_count"] = len(matched)
        coverage["matched_repositories"] = matched[:MAX_COVERAGE_NAMES]
        coverage["unmatched_repositories"] = sorted(set(repos) - set(matched))[:MAX_COVERAGE_NAMES]

        files = select(
            positive,
            func.row_number().over(
                partition_by=(positive.c.repository, positive.c.path),
                order_by=(positive.c.score.desc(), positive.c.id),
            ).label("file_rank"),
        ).subquery()
        repo_slots = select(
            files,
            func.row_number().over(
                partition_by=files.c.repository,
                order_by=(files.c.file_rank, files.c.score.desc(), files.c.path, files.c.id),
            ).label("slot"),
        ).subquery()
        limit = MAX_PROJECT_PASSAGES if named else MAX_PORTFOLIO_PASSAGES
        stmt = (
            select(Chunk, repo_slots.c.score, repo_slots.c.repository)
            .join(repo_slots, repo_slots.c.id == Chunk.id)
            .join(repo_scores, repo_scores.c.repository == repo_slots.c.repository)
            .where(repo_slots.c.slot <= (MAX_PROJECT_PASSAGES if named else 3))
            # Give each repository one passage before spending the remaining slots on more files.
            .order_by(repo_slots.c.slot, repo_scores.c.top_score.desc(), repo_slots.c.repository)
            .limit(limit + 1)
        )
        rows = db.execute(stmt).all()
        selected = rows[:limit]
        coverage["repositories_in_context"] = list(dict.fromkeys(repo for _, _, repo in selected))
        coverage["truncated"] = (
            len(rows) > limit
            or coverage["matched_repository_count"] > len(coverage["repositories_in_context"])
        )
        return [
            {
                "id": chunk.id,
                "content": chunk.content,
                "source": chunk.source,
                "collection": chunk.collection,
                "score": score,
            }
            for chunk, score, _ in selected
        ], coverage
