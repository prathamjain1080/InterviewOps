from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, Field


def validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Use a valid IANA timezone, such as Asia/Kolkata or UTC") from exc
    return value


Timezone = Annotated[str, AfterValidator(validate_timezone)]

ChatQuestion = Annotated[str, Field(min_length=1, max_length=1200)]


class ChatTurn(BaseModel):
    question: ChatQuestion
    answer: str = Field(max_length=4000)


class EvidenceChatInput(BaseModel):
    question: ChatQuestion
    opportunity_id: str | None = None
    history: list[ChatTurn] = Field(default_factory=list, max_length=4)
    repository: str | None = Field(default=None, max_length=201, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    course_only: bool = False


class TechnicalMemoryInput(BaseModel):
    category: Literal["skill", "achievement", "shortcoming", "project", "dsa", "resume", "goal"]
    title: str = Field(min_length=1, max_length=120)
    detail: str = Field(min_length=1, max_length=3000)


Track = Literal[
    "project", "behavioral", "system-design", "software-fundamentals", "ai-systems", "algorithm-reasoning"
]


class OpportunityInput(BaseModel):
    company: str = Field(min_length=1, max_length=150)
    role: str = Field(min_length=1, max_length=150)
    job_description: str = Field(min_length=20, max_length=40000)
    track: Track = "project"
    priority: int = Field(default=2, ge=1, le=3)


class RoundInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    track: Track
    starts_at: str
    timezone: Timezone = "Asia/Kolkata"


class MockInput(BaseModel):
    opportunity_id: str
    track: Track = "project"
    round_id: str | None = None


class StudyPracticeInput(BaseModel):
    opportunity_id: str | None = None
    track: Track = "project"
    focus: str = Field(default="", max_length=800)


class ResumeInput(BaseModel):
    value: str = Field(min_length=1, max_length=30000)
    expected_version: int = Field(ge=1)
    code: str = Field(default="", max_length=20000)


class Evidence(BaseModel):
    id: str
    content: str
    source: dict
    score: float = 0


class Brief(BaseModel):
    summary: str
    competencies: list[str]
    uncertainties: list[str] = []
    citations: list[str] = []


class Research(BaseModel):
    findings: list[str]
    missing_evidence: list[str] = []
    citations: list[str] = []


class PrepTask(BaseModel):
    title: str
    minutes: int = Field(ge=15, le=120)
    skill: str
    rationale: str
    citations: list[str] = []


class Preparation(BaseModel):
    tasks: list[PrepTask] = Field(min_length=1, max_length=8)


class Question(BaseModel):
    question: str
    competency: str
    is_followup: bool = False
    citations: list[str] = []


class Dimension(BaseModel):
    name: str
    score: int = Field(ge=1, le=5)
    evidence: str
    improvement: str
    evidence_turn: int | None = None


class AnswerReview(BaseModel):
    turn: int = Field(ge=1)
    question: str
    answer: str
    code: str = ""
    verdict: Literal["not_answered", "incorrect", "partial", "strong"]
    score: int = Field(ge=1, le=5)
    explanation: str
    what_went_well: list[str] = []
    missing_points: list[str] = []
    expected_answer: str
    sample_code: str = ""
    citations: list[str] = []


class Evaluation(BaseModel):
    summary: str
    dimensions: list[Dimension]
    strengths: list[str]
    improvements: list[str]
    citations: list[str] = []
    answer_reviews: list[AnswerReview] = []
    version: str = "2.0"


class ScheduleInput(BaseModel):
    start: str
    end: str
    timezone: Timezone = "Asia/Kolkata"
    reschedule: bool = False


class TaskUpdate(BaseModel):
    status: Literal["todo", "done"]
    expected_version: int = Field(ge=1)


class RetryInput(BaseModel):
    expected_version: int = Field(ge=1)


class ApprovalInput(BaseModel):
    decision: Literal["approve", "reject"]
    expected_version: int


class EmailInput(BaseModel):
    message_id: str
    opportunity_id: str


class ReplyInput(BaseModel):
    opportunity_id: str
    message_id: str
    text: str = Field(min_length=1, max_length=10000)


class GithubInput(BaseModel):
    opportunity_id: str | None = None
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    path: str = Field(default="README.md", min_length=1, max_length=300)


class GithubRepositoryInput(BaseModel):
    repository: str = Field(max_length=201, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    folder: str = Field(default="", max_length=300)
    opportunity_id: str | None = None
