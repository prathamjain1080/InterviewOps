import { ArrowUpRight, Check, ChevronDown, ListPlus } from "lucide-react";
import type { ReactNode } from "react";

export type AnswerReview = {
  turn: number;
  question: string;
  answer: string;
  code: string;
  verdict: "not_answered" | "incorrect" | "partial" | "strong";
  score: number;
  explanation: string;
  what_went_well: string[];
  missing_points: string[];
  expected_answer: string;
  sample_code: string;
  citations: string[];
};

const verdicts = {
  not_answered: "Not answered",
  incorrect: "Incorrect",
  partial: "Partly correct",
  strong: "Strong answer",
};

export function AnswerReviews({
  reviews,
  rubric,
  citations,
}: {
  reviews: AnswerReview[];
  rubric: { name: string; evidence_turn?: number }[];
  citations: (ids?: string[]) => ReactNode;
}) {
  return (
    <section className="answer-reviews" aria-labelledby="answer-review-heading">
      <h3 id="answer-review-heading">Question by question</h3>
      {reviews.map((review, index) => {
        const rubricAreas = rubric.filter(
          (dimension) => dimension.evidence_turn === review.turn,
        );
        return (
          <details
            className="answer-review"
            id={`answer-review-${review.turn}`}
            key={review.turn}
            open={index === 0}
          >
            <summary>
              <span
                className="review-turn"
                aria-label={`Question ${review.turn}`}
              >
                {String(review.turn).padStart(2, "0")}
              </span>
              <span className="review-question">{review.question}</span>
              <span className="review-verdict" data-verdict={review.verdict}>
                {verdicts[review.verdict]} <strong>{review.score}/5</strong>
              </span>
              <ChevronDown
                className="review-chevron"
                size={18}
                aria-hidden="true"
              />
            </summary>
            <div className="answer-review-body">
              {rubricAreas.length > 0 && (
                <div className="review-rubric">
                  <strong>Rubric evidence</strong>
                  {rubricAreas.map((dimension) => (
                    <span key={dimension.name}>{dimension.name}</span>
                  ))}
                </div>
              )}
              <div className="review-comparison">
                <section className="review-response">
                  <h4>Your answer</h4>
                  <blockquote>
                    {review.answer || "No spoken or typed answer submitted."}
                  </blockquote>
                  {review.code && (
                    <pre tabIndex={0}>
                      <code>{review.code}</code>
                    </pre>
                  )}
                  {review.explanation && <p>{review.explanation}</p>}
                </section>
                <section className="expected-answer">
                  <h4>
                    <ArrowUpRight size={16} /> Example stronger answer
                  </h4>
                  <p>{review.expected_answer}</p>
                  {review.sample_code && (
                    <pre tabIndex={0}>
                      <code>{review.sample_code}</code>
                    </pre>
                  )}
                  {citations(review.citations)}
                </section>
              </div>
              {(review.what_went_well.length > 0 ||
                review.missing_points.length > 0) && (
                <div className="review-feedback">
                  {review.what_went_well.length > 0 && (
                    <section className="review-strengths">
                      <h4>
                        <Check size={16} /> What worked
                      </h4>
                      <ul>
                        {review.what_went_well.map((point, index) => (
                          <li key={index}>{point}</li>
                        ))}
                      </ul>
                    </section>
                  )}
                  {review.missing_points.length > 0 && (
                    <section className="review-improvements">
                      <h4>
                        <ListPlus size={16} /> What to add or correct
                      </h4>
                      <ul>
                        {review.missing_points.map((point, index) => (
                          <li key={index}>{point}</li>
                        ))}
                      </ul>
                    </section>
                  )}
                </div>
              )}
            </div>
          </details>
        );
      })}
    </section>
  );
}
