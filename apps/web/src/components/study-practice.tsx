"use client";

import { BookOpen, Loader2, Plus } from "lucide-react";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { post } from "@/lib/api";
import { Button } from "@/components/ui/button";
import styles from "./study-practice.module.css";

type StudyQuestion = {
  question: string;
  skill: string;
  answer: string;
  sample_code?: string;
  discussion_points: string[];
  citations: string[];
};

type StudySet = {
  sample: boolean;
  questions: StudyQuestion[];
};

type StudyPracticeProps = {
  opportunityId: string;
  track: string;
  citations: (ids?: string[]) => ReactNode;
  refreshUsage?: () => Promise<void>;
};

export function StudyPractice(props: StudyPracticeProps) {
  return (
    <StudyQuestions key={`${props.opportunityId}:${props.track}`} {...props} />
  );
}

function StudyQuestions({
  opportunityId,
  track,
  citations,
  refreshUsage,
}: StudyPracticeProps) {
  const [focus, setFocus] = useState("");
  const [result, setResult] = useState<StudySet | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const mounted = useRef(false);
  const requestPending = useRef(false);
  const headingId = useId();
  const fieldId = useId();

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (requestPending.current) return;
    requestPending.current = true;
    setError("");
    setLoading(true);
    try {
      const set = await post<StudySet>("/practice/questions", {
        opportunity_id: opportunityId || null,
        track,
        focus: focus.trim(),
      });
      if (mounted.current) setResult(set);
    } catch (err) {
      if (mounted.current)
        setError(
          err instanceof Error ? err.message : "Couldn’t generate questions.",
        );
    } finally {
      requestPending.current = false;
      if (mounted.current) setLoading(false);
      void refreshUsage?.().catch(() => {});
    }
  }

  return (
    <section className={styles.study} aria-labelledby={headingId}>
      <form className={styles.generator} onSubmit={generate}>
        <div className={styles.intro}>
          <span className={styles.icon}>
            <BookOpen size={21} aria-hidden="true" />
          </span>
          <div>
            <h2 id={headingId}>Study questions</h2>
            <p>
              Generate three questions with worked answers using your selected
              track and available profile evidence.
            </p>
          </div>
        </div>
        <div className={styles.fields}>
          <label htmlFor={fieldId}>
            Focus topic <small>Optional</small>
            <input
              id={fieldId}
              placeholder="e.g. Graph traversal or retries in my project"
              value={focus}
              maxLength={800}
              disabled={loading}
              onChange={(event) => setFocus(event.target.value)}
            />
          </label>
          <Button disabled={loading} type="submit">
            {loading ? (
              <Loader2 className="spin" size={16} aria-hidden="true" />
            ) : (
              <Plus size={16} aria-hidden="true" />
            )}
            {loading ? "Generating…" : "Generate questions and answers"}
          </Button>
        </div>
        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}
      </form>

      <div className="sr-only" role="status">
        {loading
          ? "Generating your study questions."
          : result
            ? `${result.questions.length} questions and example answers ready.`
            : ""}
      </div>
      {result && (
        <section className={styles.results} aria-label="Generated questions">
          <div className={styles.resultsHead}>
            <h3>Questions and answers</h3>
            {result.sample && <span>Demo examples</span>}
          </div>
          <ol>
            {result.questions.map((item, index) => (
              <li key={item.question} className={styles.card}>
                <div className={styles.question}>
                  <span className={styles.index} aria-hidden="true">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div>
                    <p className={styles.skill}>{item.skill}</p>
                    <h4>{item.question}</h4>
                  </div>
                </div>
                <div className={styles.answer}>
                  <h5>Example answer</h5>
                  <p>{item.answer}</p>
                  {item.sample_code && (
                    <pre tabIndex={0} aria-label="Example code">
                      <code>{item.sample_code}</code>
                    </pre>
                  )}
                  {item.discussion_points.length > 0 && (
                    <>
                      <h5>Points to cover</h5>
                      <ul>
                        {item.discussion_points.map((point, position) => (
                          <li key={position}>{point}</li>
                        ))}
                      </ul>
                    </>
                  )}
                  {citations(item.citations)}
                </div>
              </li>
            ))}
          </ol>
        </section>
      )}
    </section>
  );
}
