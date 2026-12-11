"use client";

import { useEffect, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { request } from "@/lib/api";
import styles from "./rag-evaluations.module.css";

type Usage = {
  input_tokens: number;
  output_tokens: number;
  cost?: number | null;
};

type Page = { id: string; page: number; label: string };
type Citation = Page & { page_verified: boolean };
type ModelResult = {
  model: string;
  answer: string;
  error: string | null;
  citations: Citation[];
  latency_ms: number;
  usage: Usage[];
  review: {
    verdict: "pass" | "partial" | "fail";
    note: string;
  };
};

type EvalCase = {
  module: string;
  topic: string;
  question: string;
  expected: string[];
  expected_pages: [string, number[]][];
  retrieved: Page[];
  retrieval_ms: number;
  retrieval_usage: Usage[];
  results: ModelResult[];
};

type RetrievalResult = {
  name: string;
  page_recall: number;
  page_hit: number;
  mrr: number;
};

type RetrievalCase = {
  question: string;
  methods: {
    name: string;
    pages: { path: string; page: number; gold: boolean | null }[];
  }[];
};

type Report = {
  id: string;
  title: string;
  created_at: string;
  models: string[];
  cases: EvalCase[];
  conclusion?: string;
  retrieval?: {
    k: number;
    methods: RetrievalResult[];
    cases: RetrievalCase[];
    note: string;
  };
};

const formatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 6,
});
const pct = new Intl.NumberFormat(undefined, {
  style: "percent",
  maximumFractionDigits: 1,
});

function usageText(calls: Usage[]) {
  if (!calls.length) return "No model call";
  const tokens = calls.reduce(
    (sum, call) => sum + call.input_tokens + call.output_tokens,
    0,
  );
  const priced = calls.filter((call) => call.cost != null);
  const amount = priced.reduce((sum, call) => sum + (call.cost ?? 0), 0);
  return `${tokens.toLocaleString()} tokens · ${priced.length ? formatter.format(amount) : "Cost unavailable"}${priced.length && priced.length !== calls.length ? " reported subtotal" : ""}`;
}

function duration(ms: number) {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function RagEvaluations({
  citations,
}: {
  citations: (ids?: string[], labels?: Record<string, string>) => ReactNode;
}) {
  const [reports, setReports] = useState<Report[] | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    request<Report[]>("/evidence/evaluations", { signal: controller.signal })
      .then(setReports)
      .catch((cause) => {
        if (!controller.signal.aborted)
          setError(
            cause instanceof Error
              ? cause.message
              : "Could not load evaluations.",
          );
      });
    return () => controller.abort();
  }, [attempt]);

  if (error)
    return (
      <section
        className={`panel ${styles.report}`}
        aria-label="RAG evaluations"
      >
        <p role="alert">{error}</p>
        <Button
          variant="outline"
          onClick={() => {
            setError("");
            setAttempt((n) => n + 1);
          }}
        >
          Retry
        </Button>
      </section>
    );
  if (!reports)
    return (
      <p className="panel" role="status">
        Loading evaluations…
      </p>
    );

  const report = reports.find((item) => item.id === selected) ?? reports[0];
  if (!report)
    return <p className="panel">Saved RAG evaluations will appear here.</p>;

  const comparison = report.models.map((model) => {
    const results = report.cases.flatMap((item) =>
      item.results.filter((result) => result.model === model),
    );
    const pages = results.flatMap((item) => item.citations);
    const times = results
      .filter((item) => item.usage.length > 0)
      .map((item) => item.latency_ms)
      .sort((a, b) => a - b);
    const middle = Math.floor(times.length / 2);
    const medianMs = times.length
      ? (times[middle] + times[Math.floor((times.length - 1) / 2)]) / 2
      : null;
    return {
      model,
      passed: results.filter((item) => item.review.verdict === "pass").length,
      verified: pages.filter((item) => item.page_verified).length,
      citations: pages.length,
      results,
      medianMs,
    };
  });

  return (
    <section className={styles.report} aria-labelledby="rag-evaluation-heading">
      <header className={`panel ${styles.overview}`}>
        <div>
          <h2 id="rag-evaluation-heading">{report.title}</h2>
          <p className="muted">
            {report.cases.length} test questions · Same retrieved passages for
            both answer models
          </p>
          <p className="muted">
            Answers were reviewed against expected points. Page checks match the
            retrieved text to the original PDFs.
          </p>
        </div>
        {reports.length > 1 && (
          <label className={styles.reportPicker}>
            Saved evaluation
            <select
              value={report.id}
              onChange={(event) => setSelected(event.target.value)}
            >
              {reports.map((item) => (
                <option value={item.id} key={item.id}>
                  {item.title} ·{" "}
                  {new Date(item.created_at).toLocaleDateString()}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className={styles.comparison}>
          {comparison.map((entry) => (
            <dl className={styles.metrics} key={entry.model}>
              <div>
                <dt>{entry.model}</dt>
                <dd>
                  <strong>
                    {entry.passed}/{entry.results.length}
                  </strong>{" "}
                  passed
                </dd>
              </div>
              <div>
                <dt>Original PDF page matches</dt>
                <dd>
                  {entry.verified}/{entry.citations} citations
                </dd>
              </div>
              <div>
                <dt>Answer generation</dt>
                <dd>
                  {usageText(entry.results.flatMap((item) => item.usage))}
                </dd>
              </div>
              <div>
                <dt>Median answer time</dt>
                <dd>
                  {entry.medianMs === null
                    ? "Unavailable"
                    : duration(entry.medianMs)}
                </dd>
              </div>
            </dl>
          ))}
        </div>
        {report.conclusion && (
          <p className={styles.conclusion}>{report.conclusion}</p>
        )}
      </header>
      {report.retrieval && (
        <details className={`panel ${styles.methodDisclosure}`}>
          <summary>
            <ChevronRight size={18} aria-hidden="true" />
            <strong>
              Compare {report.retrieval.methods.length} retrieval methods
            </strong>
            <small>Top {report.retrieval.k}</small>
          </summary>
          <div className={styles.overview}>
            <div className={styles.retrievalMethods}>
              {report.retrieval.methods.map((method) => (
                <dl key={method.name} className={styles.metrics}>
                  <div>
                    <dt>Method</dt>
                    <dd>
                      <strong>{method.name}</strong>
                    </dd>
                  </div>
                  <div>
                    <dt>Questions with a matching page</dt>
                    <dd>{pct.format(method.page_hit)}</dd>
                  </div>
                  <div>
                    <dt>Expected page recall</dt>
                    <dd>{pct.format(method.page_recall)}</dd>
                  </div>
                  <div>
                    <dt>Mean reciprocal rank</dt>
                    <dd>{method.mrr.toFixed(3)}</dd>
                  </div>
                </dl>
              ))}
            </div>
            <p className="muted">{report.retrieval.note}</p>
          </div>
        </details>
      )}
      <div className={`panel ${styles.cases}`}>
        <h3>Test questions</h3>
        {report.cases.map((item) => {
          const rankings = report.retrieval?.cases.find(
            (row) => row.question === item.question,
          );
          return (
            <details className={styles.case} key={item.question}>
              <summary>
                <ChevronRight size={18} aria-hidden="true" />
                <span>
                  <strong>{item.topic}</strong>
                  <small>{item.module}</small>
                </span>
                <span className={styles.caseResult}>
                  {
                    item.results.filter((row) => row.review.verdict === "pass")
                      .length
                  }
                  /{item.results.length} passed
                </span>
              </summary>
              <div className={styles.caseBody}>
                <h4>{item.question}</h4>
                <section aria-label="Expected answer">
                  <h5>Expected answer points</h5>
                  <ul>
                    {item.expected.map((point) => (
                      <li key={point}>{point}</li>
                    ))}
                  </ul>
                  {item.expected_pages.length > 0 && (
                    <p className="muted">
                      Reference pages ·{" "}
                      {item.expected_pages
                        .map(
                          ([name, pages]) => `${name}, pp. ${pages.join(", ")}`,
                        )
                        .join(" · ")}
                    </p>
                  )}
                </section>
                <section aria-label="Shared retrieval">
                  <h5>Shared retrieval</h5>
                  <p className="muted">
                    {item.retrieved.length} passages ·{" "}
                    {duration(item.retrieval_ms)} ·{" "}
                    {usageText(item.retrieval_usage)}
                  </p>
                  {item.retrieved.length > 0 &&
                    citations(
                      item.retrieved.map((page) => page.id),
                      Object.fromEntries(
                        item.retrieved.map((page) => [
                          page.id,
                          `${page.label} · Page ${page.page}`,
                        ]),
                      ),
                    )}
                  {rankings && (
                    <details className={styles.rankings}>
                      <summary>Compare retrieved pages by method</summary>
                      {rankings.methods.map((method) => (
                        <div key={method.name}>
                          <h5>{method.name}</h5>
                          <ol>
                            {method.pages.map((page, index) => (
                              <li key={`${page.path}-${page.page}-${index}`}>
                                {page.path.split("/").at(-1)} · Page {page.page}
                                {page.gold ? " · Reference match" : ""}
                              </li>
                            ))}
                          </ol>
                        </div>
                      ))}
                    </details>
                  )}
                </section>
                <div className={styles.comparison}>
                  {item.results.map((result) => (
                    <section
                      className={styles.answer}
                      key={result.model}
                      aria-label={result.model}
                    >
                      <h5>{result.model}</h5>
                      <p
                        className={styles.verdict}
                        data-verdict={result.review.verdict}
                      >
                        {
                          {
                            pass: "Passed",
                            partial: "Partial",
                            fail: "Failed",
                          }[result.review.verdict]
                        }
                      </p>
                      <p>{result.review.note}</p>
                      <p className={styles.answerText}>
                        {result.error ?? result.answer}
                      </p>
                      {result.citations.length > 0 && (
                        <>
                          <p className="muted">
                            {
                              result.citations.filter(
                                (cite) => cite.page_verified,
                              ).length
                            }
                            /{result.citations.length} citations matched the
                            original PDF pages
                          </p>
                          {citations(
                            result.citations.map((cite) => cite.id),
                            Object.fromEntries(
                              result.citations.map((cite) => [
                                cite.id,
                                cite.label,
                              ]),
                            ),
                          )}
                        </>
                      )}
                      <p className="muted">
                        {duration(result.latency_ms)} ·{" "}
                        {usageText(result.usage)}
                      </p>
                    </section>
                  ))}
                </div>
              </div>
            </details>
          );
        })}
      </div>
    </section>
  );
}
