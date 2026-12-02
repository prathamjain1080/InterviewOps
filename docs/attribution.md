# Dependencies and contributions

Original application code was developed for InterviewOps with AI coding assistance. The project does not vendor an existing interview product or claim its dependencies as original work.

| Component | Upstream | Use |
| --- | --- | --- |
| Next.js / React | Vercel / Meta | Frontend application |
| Tailwind CSS | Tailwind Labs | Styling pipeline |
| shadcn/ui conventions, Radix Slot, CVA | shadcn / Radix / CVA | Locally maintained Button primitive and component conventions |
| Lucide | Lucide contributors | Interface icons |
| New Job icon | [Icons8](https://icons8.com/icon/WM2Gd7Kw8Ewy/new-job) | Browser favicon |
| FastAPI / Pydantic | FastAPI / Pydantic contributors | API and typed contracts |
| SQLAlchemy / Alembic | SQLAlchemy contributors | Storage and migrations |
| PostgreSQL / pgvector | PostgreSQL / pgvector contributors | Durable records and vector search |
| LangGraph | LangChain | Workflow orchestration, interrupts, checkpointing |
| LangSmith | LangChain | Traces and evaluation experiment management |
| OpenRouter | OpenRouter | All hosted model inference |
| Authlib / cryptography | Upstream contributors | OAuth and token encryption |
| pypdf | pypdf contributors | Text-based PDF extraction |
| boto3 / MinIO | AWS / MinIO | S3-compatible object storage |
| pytest / httpx | Upstream contributors | Behavior tests and HTTP transport |
| uv / pnpm | Astral / pnpm | Dependency management |

Exact dependency versions are in `apps/api/uv.lock` and `pnpm-lock.yaml`. Upstream license and service terms apply; MinIO licensing should be reviewed for your intended distribution model. No product source license is granted by this attribution file.

All seeded resumes, companies, invitations, architecture notes, and technical study notes are synthetic/original fixtures. The short technical notes link to official documentation for further reading and are not copied interview question banks. Model output remains generated content and requires validation.
