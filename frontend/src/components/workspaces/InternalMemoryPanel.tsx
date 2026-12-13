"use client";

import { useEffect, useRef, useState } from "react";
import {
  getInternalMemory,
  recallInternalMemory,
  type InternalMemoryCounts,
  type InternalRecallResult,
} from "@/lib/workspaces";

const categories = [
  ["working", "Working"],
  ["episodic", "Past activity"],
  ["procedural", "Completed workflows"],
  ["operational", "Agent operations"],
  ["explicit", "Saved memories"],
] as const;

export function InternalMemoryPanel() {
  const [counts, setCounts] =
    useState<InternalMemoryCounts | null>(null);

  const [query, setQuery] = useState("");
  const [result, setResult] =
    useState<InternalRecallResult | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  const active = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    void getInternalMemory(controller.signal)
      .then(data => {
        if (!controller.signal.aborted) {
          setCounts(data);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setCounts(null);
          setError("Internal memory unavailable.");
        }
      });

    return () => controller.abort();
  }, [refreshKey]);

  useEffect(() => {
    return () => active.current?.abort();
  }, []);

  async function search() {
    active.current?.abort();

    const controller = new AbortController();
    active.current = controller;

    setBusy(true);
    setError("");
    setResult(null);

    try {
      const data = await recallInternalMemory(
        query,
        controller.signal,
      );

      if (!controller.signal.aborted) {
        setResult(data);
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Memory recall failed.",
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false);
      }
    }
  }

  function clear() {
    active.current?.abort();
    setQuery("");
    setResult(null);
    setError("");
    setBusy(false);
  }

  return (
    <section className="panel fw-form"
      aria-label="Automatic internal memory">

      <h2>Internal memory</h2>

      <p className="muted">
        Recent retained conversations, workspace records
        and workflow activity. Processed locally.
      </p>

      {counts && (
        <div className="fw-fields">
          {categories.map(([key, label]) => (
            <div key={key}>
              <small className="muted">{label}</small>
              <p><strong>{counts[key]}</strong></p>
            </div>
          ))}
        </div>
      )}

      <small className="muted">
        Recent index: up to 20 records per category.
        Not total lifetime memory.
      </small>

      <button
        type="button"
        className="secondary-button"
        onClick={() => {
          setError("");
          setRefreshKey(value => value + 1);
        }}
      >
        Refresh memory index
      </button>

      <form
        onSubmit={event => {
          event.preventDefault();
          void search();
        }}
      >
        <label>
          Search internal memory
          <input
            value={query}
            maxLength={500}
            placeholder="Search past activity or preferences"
            onChange={event => {
              setQuery(event.target.value);
              active.current?.abort();
              setResult(null);
              setBusy(false);
              setError("");
            }}
          />
        </label>

        <div className="fw-actions">
          <button
            type="submit"
            className="secondary-button fw-primary"
            disabled={busy || !query.trim()}
          >
            {busy ? "Searching..." : "Recall locally"}
          </button>

          <button
            type="button"
            className="secondary-button"
            onClick={clear}
          >
            Clear
          </button>
        </div>
      </form>

      {error && (
        <p className="notice error-notice" role="alert">
          {error}
        </p>
      )}

      {result && (
        <div aria-live="polite">
          <p className="muted">
            {result.matches.length} matches.
            Context: {result.input_bytes} bytes.
          </p>

          {!result.matches.length && (
            <p>No relevant local records found.</p>
          )}

          {result.matches.map(item => (
            <article
              className="panel"
              key={item.source + ":" + item.id}
            >
              <strong>{item.title}</strong>
              <p className="muted">
                {item.source} · {
                  new Date(
                    item.updated_at * 1000
                  ).toLocaleDateString()
                }
              </p>
              <p style={{
                whiteSpace: "pre-wrap",
                overflowWrap: "anywhere",
              }}>
                {item.content}
              </p>
            </article>
          ))}
        </div>
      )}

      <small className="muted">
        Keyword recall only. No external AI processing.
        Learned semantic preferences are not enabled.
      </small>
    </section>
  );
}
