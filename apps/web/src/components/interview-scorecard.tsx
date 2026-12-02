import { ArrowDownRight, CheckCheck, ListChecks } from "lucide-react";
import type { ReactNode } from "react";
import { AnswerReviews, type AnswerReview } from "@/components/answer-reviews";

export type Evaluation = {
  summary: string;
  dimensions: {
    name: string;
    score: number;
    evidence: string;
    improvement: string;
    evidence_turn?: number;
  }[];
  strengths: string[];
  improvements: string[];
  citations: string[];
  answer_reviews?: AnswerReview[];
};

export function InterviewScorecard({
  evaluation,
  answerCount,
  citations,
  reviewAction,
}: {
  evaluation: Evaluation;
  answerCount: number;
  citations: (ids?: string[]) => ReactNode;
  reviewAction?: ReactNode;
}) {
  const {
    dimensions,
    summary,
    strengths,
    improvements,
    answer_reviews: reviews,
  } = evaluation;
  const average = dimensions.length
    ? (
        dimensions.reduce((total, dimension) => total + dimension.score, 0) /
        dimensions.length
      ).toFixed(1)
    : null;
  return (
    <section
      className="interview-scorecard"
      aria-labelledby="scorecard-heading"
    >
      <div className="scorecard-lead">
        <div className="scorecard-summary">
          <CheckCheck size={22} />
          <h2 id="scorecard-heading">Interview debrief</h2>
          <p>{summary}</p>
        </div>
        <dl className="scorecard-metrics">
          <div>
            <dt>Average rubric score</dt>
            <dd className={average === null ? "is-unavailable" : undefined}>
              {average ?? "Unavailable"}{" "}
              {average !== null && <small>/ 5</small>}
            </dd>
          </div>
          <div>
            <dt>Answers saved</dt>
            <dd>{answerCount}</dd>
          </div>
        </dl>
      </div>
      <p className="scorecard-note">
        Speech pace, filler count, and session duration are unavailable for this
        interview.
      </p>
      {reviews?.length ? (
        <AnswerReviews
          reviews={reviews}
          rubric={dimensions}
          citations={citations}
        />
      ) : (
        reviewAction
      )}
      {(dimensions.length > 0 || evaluation.citations.length > 0) && (
        <div className="scorecard-section">
          <h3>Skills breakdown</h3>
          <div className="score-grid">
            {dimensions.map((dimension) => {
              const hasReview = reviews?.some(
                (review) => review.turn === dimension.evidence_turn,
              );
              return (
                <article key={dimension.name}>
                  <div className="section-head">
                    <h4>{dimension.name}</h4>
                    <span>
                      {dimension.score}
                      <small> / 5</small>
                    </span>
                  </div>
                  <div className="score-bar" aria-hidden="true">
                    <i style={{ width: `${dimension.score * 20}%` }} />
                  </div>
                  {dimension.evidence?.trim() && (
                    <blockquote>{dimension.evidence}</blockquote>
                  )}
                  {hasReview && (
                    <a
                      href={`#answer-review-${dimension.evidence_turn}`}
                      onClick={(event) => {
                        if (
                          event.altKey ||
                          event.ctrlKey ||
                          event.metaKey ||
                          event.shiftKey
                        )
                          return;
                        const review = document.getElementById(
                          `answer-review-${dimension.evidence_turn}`,
                        );
                        if (!review) return;
                        event.preventDefault();
                        review.setAttribute("open", "");
                        review
                          .querySelector("summary")
                          ?.focus({ preventScroll: true });
                        review.scrollIntoView({ block: "start" });
                      }}
                    >
                      From answer {dimension.evidence_turn}
                    </a>
                  )}
                  <p>{dimension.improvement}</p>
                </article>
              );
            })}
          </div>
          {citations(evaluation.citations)}
        </div>
      )}
      {(strengths.length > 0 || improvements.length > 0) && (
        <div className="scorecard-coaching">
          {strengths.length > 0 && (
            <section>
              <h3>
                <ListChecks size={17} /> What went well
              </h3>
              <ul>
                {strengths.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </section>
          )}
          {improvements.length > 0 && (
            <section>
              <h3>
                <ArrowDownRight size={17} /> What to practice next
              </h3>
              <ul>
                {improvements.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </section>
  );
}
