"use client";

import { Fragment, useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { post, request } from "@/lib/api";
import styles from "./openrouter-costs.module.css";

type UsageRequest = {
  id: string;
  agent: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  reported_cost: number | null;
  can_fetch_cost: boolean;
  can_fetch_details: boolean;
  generation_id: string | null;
  created_at: string;
};

type UsageGroup = {
  name: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  reported_cost: number | null;
  unpriced_calls: number;
  avg_latency_ms: number;
};

type UsageSummary = { by_model: UsageGroup[]; by_agent: UsageGroup[] };

const generationFields = [
  ["provider_name", "Provider", "text"],
  ["model", "Model", "text"],
  ["router", "Router", "text"],
  ["service_tier", "Service tier", "text"],
  ["finish_reason", "Finish reason", "text"],
  ["native_finish_reason", "Provider finish reason", "text"],
  ["is_byok", "Bring your own key", "boolean"],
  ["cancelled", "Cancelled", "boolean"],
  ["streamed", "Streamed", "boolean"],
  ["tokens_prompt", "Input tokens", "number"],
  ["tokens_completion", "Output tokens", "number"],
  ["native_tokens_prompt", "Provider input tokens", "number"],
  ["native_tokens_completion", "Provider output tokens", "number"],
  ["native_tokens_cached", "Provider cached tokens", "number"],
  ["native_tokens_reasoning", "Provider reasoning tokens", "number"],
  ["native_tokens_completion_images", "Provider image output tokens", "number"],
  ["latency", "OpenRouter latency", "ms"],
  ["generation_time", "Generation time", "ms"],
  ["moderation_latency", "Moderation latency", "ms"],
  ["upstream_inference_cost", "Upstream inference cost", "cost"],
] as const;

type GenerationDetails = {
  id: string;
  total_cost: number | null;
} & Partial<
  Record<(typeof generationFields)[number][0], string | number | boolean>
>;

type OpenGeneration = {
  id: string;
  details?: GenerationDetails;
  error?: string;
};

const count = new Intl.NumberFormat();
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 8,
});

export function OpenRouterCostAmount({ value }: { value: number | null }) {
  if (value === null) return <span className="muted">Unavailable</span>;
  if (value > 0 && value < 0.00000001)
    return <span title={String(value)}>&lt;$0.00000001</span>;
  return <span title={String(value)}>{dollars.format(value)}</span>;
}

function generationValue(value: string | number | boolean, format: string) {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value !== "number") return value;
  if (format === "cost") return <OpenRouterCostAmount value={value} />;
  return count.format(value) + (format === "ms" ? " ms" : "");
}

function GenerationMetadata({ data }: { data: GenerationDetails }) {
  return (
    <dl className={styles.metadata}>
      <div>
        <dt>OpenRouter total cost</dt>
        <dd>
          <OpenRouterCostAmount value={data.total_cost} />
        </dd>
      </div>
      {generationFields.map(([field, label, format]) => {
        const value = data[field];
        if (value === undefined) return null;
        return (
          <div key={field}>
            <dt>{label}</dt>
            <dd>{generationValue(value, format)}</dd>
          </div>
        );
      })}
    </dl>
  );
}

function UsageBreakdown({
  title,
  groups,
}: {
  title: string;
  groups: UsageGroup[];
}) {
  return (
    <div
      className={styles.scroll}
      tabIndex={0}
      role="region"
      aria-label={title}
    >
      <table>
        <caption>{title}</caption>
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Calls</th>
            <th scope="col">Input tokens</th>
            <th scope="col">Output tokens</th>
            <th scope="col">Avg. latency</th>
            <th scope="col">Reported cost</th>
            <th scope="col">Unpriced calls</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((group) => (
            <tr key={group.name}>
              <th scope="row">{group.name}</th>
              <td>{count.format(group.calls)}</td>
              <td>{count.format(group.input_tokens)}</td>
              <td>{count.format(group.output_tokens)}</td>
              <td>{count.format(group.avg_latency_ms)} ms</td>
              <td>
                <OpenRouterCostAmount value={group.reported_cost} />
              </td>
              <td>{count.format(group.unpriced_calls)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function OpenRouterCosts({
  refreshDashboard,
}: {
  refreshDashboard: () => Promise<void>;
}) {
  const [rows, setRows] = useState<UsageRequest[]>([]);
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [lookupId, setLookupId] = useState<string | null>(null);
  const [generation, setGeneration] = useState<OpenGeneration | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [visible, setVisible] = useState(20);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError("");
    try {
      const [recent, grouped] = await Promise.all([
        request<UsageRequest[]>("/usage", { signal }),
        request<UsageSummary>("/usage/summary", { signal }),
      ]);
      if (!signal?.aborted) {
        setRows(recent);
        setSummary(grouped);
      }
    } catch (e) {
      if (!signal?.aborted)
        setError(
          e instanceof Error ? e.message : "Could not load model usage.",
        );
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  async function fetchCost(id: string) {
    setLookupId(id);
    setError("");
    setStatus("");
    try {
      const { reported_cost } = await post<{ reported_cost: number }>(
        `/usage/${id}/cost`,
      );
      setRows((items) =>
        items.map((item) =>
          item.id === id
            ? { ...item, reported_cost, can_fetch_cost: false }
            : item,
        ),
      );
      setStatus("OpenRouter cost saved.");
      await Promise.all([load(), refreshDashboard()]);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Could not fetch cost from OpenRouter.",
      );
    } finally {
      setLookupId(null);
    }
  }

  async function showGeneration(id: string) {
    if (generation?.id === id) {
      setGeneration(null);
      return;
    }
    setGeneration({ id });
    try {
      const details = await request<GenerationDetails>(
        `/usage/${id}/generation`,
      );
      setGeneration({ id, details });
    } catch (e) {
      setGeneration({
        id,
        error:
          e instanceof Error ? e.message : "Could not load generation details.",
      });
    }
  }

  return (
    <section
      className={`panel ${styles.panel}`}
      aria-labelledby="openrouter-usage-heading"
    >
      <div className="section-head">
        <h3 id="openrouter-usage-heading">OpenRouter costs</h3>
        <Button
          variant="outline"
          size="sm"
          disabled={loading || lookupId !== null}
          onClick={() => {
            setStatus("");
            void Promise.all([load(), refreshDashboard()]).catch(() =>
              setError("Could not refresh usage totals."),
            );
          }}
        >
          Refresh usage
        </Button>
      </div>
      <p className="muted">
        Costs in USD cover your recorded InterviewOps requests. Unpriced calls
        are excluded from cost totals.
      </p>
      <a
        href="https://openrouter.ai/activity"
        target="_blank"
        rel="noopener noreferrer"
      >
        View account-wide OpenRouter activity
      </a>
      {error && (
        <p className="error-inline" role="alert">
          {error}
        </p>
      )}
      {status && (
        <p className="muted" role="status">
          {status}
        </p>
      )}
      {loading && !summary && (
        <p className="muted" role="status">
          Loading model usage…
        </p>
      )}
      {summary && !rows.length && (
        <p className="muted">
          Your model requests will appear here when recorded.
        </p>
      )}
      {summary && rows.length > 0 && (
        <>
          <UsageBreakdown title="Usage by model" groups={summary.by_model} />
          <UsageBreakdown
            title="Usage by agent or operation"
            groups={summary.by_agent}
          />
          <div
            className={styles.scroll}
            tabIndex={0}
            role="region"
            aria-label="Recent requests"
          >
            <table>
              <caption>
                Recent requests ({Math.min(visible, rows.length)} of{" "}
                {rows.length})
              </caption>
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">Model and operation</th>
                  <th scope="col">Input tokens</th>
                  <th scope="col">Output tokens</th>
                  <th scope="col">Latency</th>
                  <th scope="col">Reported cost</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(0, visible).map((row) => (
                  <Fragment key={row.id}>
                    <tr>
                      <td>
                        <time dateTime={row.created_at}>
                          {new Date(row.created_at).toLocaleString()}
                        </time>
                      </td>
                      <th scope="row">
                        {row.model}
                        <small>{row.agent}</small>
                        {row.generation_id && (
                          <small
                            className={styles.generation}
                            title={row.generation_id}
                          >
                            {row.generation_id}
                          </small>
                        )}
                      </th>
                      <td>{count.format(row.input_tokens)}</td>
                      <td>{count.format(row.output_tokens)}</td>
                      <td>{count.format(row.latency_ms)} ms</td>
                      <td>
                        <OpenRouterCostAmount value={row.reported_cost} />
                        {row.can_fetch_cost && (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={lookupId !== null || loading}
                            onClick={() => void fetchCost(row.id)}
                          >
                            {lookupId === row.id ? "Fetching…" : "Fetch cost"}
                          </Button>
                        )}
                        {row.can_fetch_details && (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={
                              !!generation &&
                              !generation.details &&
                              !generation.error
                            }
                            aria-expanded={generation?.id === row.id}
                            aria-controls={
                              generation?.id === row.id
                                ? `generation-${row.id}`
                                : undefined
                            }
                            onClick={() => void showGeneration(row.id)}
                          >
                            {generation?.id === row.id
                              ? "Hide details"
                              : "Provider details"}
                          </Button>
                        )}
                      </td>
                    </tr>
                    {generation?.id === row.id && (
                      <tr
                        id={`generation-${row.id}`}
                        className={styles.details}
                      >
                        <td colSpan={6}>
                          <strong>OpenRouter generation</strong>
                          {generation.details ? (
                            <GenerationMetadata data={generation.details} />
                          ) : generation.error ? (
                            <p className="error-inline" role="alert">
                              {generation.error}
                            </p>
                          ) : (
                            <p className="muted" role="status">
                              Loading generation details…
                            </p>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          {visible < rows.length && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => setVisible((n) => n + 20)}
            >
              Show 20 more requests
            </Button>
          )}
        </>
      )}
    </section>
  );
}
