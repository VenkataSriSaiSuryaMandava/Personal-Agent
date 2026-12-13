"use client";

import { useRef, useState } from "react";
import {
  prepareMemoryContext,
  type WorkspaceRecord,
} from "@/lib/workspaces";

type ContextMetrics = {
  revision: number;
  inputBytes: number;
  serializedBytes: number;
};

export default function MemoryContextPanel({
  records,
}: {
  records: WorkspaceRecord[];
}) {
  const [selection, setSelection] = useState("");
  const [result, setResult] = useState<ContextMetrics | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const operation = useRef(false);

  const available = records.filter(
    record => record.workspace === "memory" && record.status === "active",
  );

  const selected = available.find(
    record => record.id + ":" + record.revision === selection,
  );

  async function prepare() {
    if (!selected || operation.current) return;

    operation.current = true;
    setBusy(true);
    setError("");
    setResult(null);

    try {
      const data = await prepareMemoryContext(selected);

      // Display measured metadata only.
      // Do not retain or render the private transcript.
      setResult({
        revision: selected.revision,
        inputBytes: data.input_bytes,
        serializedBytes: data.serialized_bytes,
      });
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Context preparation unavailable.",
      );
    } finally {
      operation.current = false;
      setBusy(false);
    }
  }

  return (
    <section className="panel fw-form" aria-label="Local memory context">
      <h2>Prepare memory context</h2>
      <p className="muted">
        Explicitly select a saved memory for local context preparation.
        Nothing is sent to an AI provider.
      </p>

      <div className="fw-fields">
        <label>
          Active memory
          <select
            value={selected ? selection : ""}
            disabled={busy || !available.length}
            onChange={event => {
              setSelection(event.target.value);
              setResult(null);
              setError("");
            }}
          >
            <option value="">Select a memory</option>
            {available.map(record => (
              <option
                key={record.id}
                value={record.id + ":" + record.revision}
              >
                {record.title}
              </option>
            ))}
          </select>
        </label>
      </div>

      {!available.length && (
        <p className="muted">Save or activate a memory to get started.</p>
      )}

      <div className="fw-actions">
        <button
          type="button"
          className="secondary-button"
          disabled={!selected || busy}
          onClick={() => void prepare()}
        >
          {busy ? "Preparing..." : "Prepare local context"}
        </button>
      </div>

      {error && <p role="alert">{error}</p>}

      {selected && result && result.revision === selected.revision && (
        <div role="status">
          <strong>Local context validated</strong>
          <p>Memory revision: {result.revision}</p>
          <p>Input size: {result.inputBytes.toLocaleString()} bytes</p>
          <p>Serialized size: {result.serializedBytes.toLocaleString()} bytes</p>
          <p className="muted">No external execution requested.</p>
        </div>
      )}
    </section>
  );
}
