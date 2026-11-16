import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueries } from "@tanstack/react-query";
import { UploadCloud, Loader2 } from "lucide-react";
import { api } from "./api";
import type { Submission, Run } from "./types";
import { Badge, ErrorBox } from "./components";

interface Item {
  submission?: Submission;
  error?: string;
  message?: string;
  uploading?: boolean;
}
const active = (run?: Run) =>
  !run || ["PENDING", "RUNNING"].includes(run.status);
export default function BatchUpload() {
  const [files, setFiles] = useState<File[]>([]);
  const [results, setResults] = useState<Record<number, Item>>({});
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const queries = useQueries({
    queries: files.map((_, index) => {
      const runId = results[index]?.submission?.run_id;
      return {
        queryKey: ["run", runId],
        queryFn: () => api<Run>("/runs/" + runId),
        enabled: !!runId,
        refetchInterval: (q: { state: { data?: Run } }) =>
          active(q.state.data) ? 750 : false,
      };
    }),
  });
  const linked = (index: number) => {
    const submission = results[index]?.submission;
    const run = queries[index]?.data;
    return !!(
      run?.extraction_metadata?.linked_existing_invoice ||
      ["LINKED_EXISTING", "ALREADY_PROCESSING"].includes(
        submission?.disposition || "",
      ) ||
      (submission &&
        files.some(
          (_, i) =>
            i < index && results[i]?.submission?.run_id === submission.run_id,
        ))
    );
  };
  const completed = files.filter(
    (_, i) =>
      !results[i]?.uploading &&
      (results[i]?.error || (queries[i]?.data && !active(queries[i].data))),
  ).length;
  const processing = busy || (submitted && completed < files.length);
  const summary = (decision: string) =>
    files.filter(
      (_, i) =>
        !linked(i) &&
        queries[i]?.data?.status === "COMPLETED" &&
        queries[i]?.data?.decision === decision,
    ).length;
  const failed = files.filter(
    (_, i) =>
      !results[i]?.uploading &&
      (results[i]?.error || queries[i]?.data?.status === "FAILED"),
  ).length;
  function choose(selected: File[]) {
    if (selected.length > 10) {
      setError("Select at most 10 PDFs per batch.");
      return;
    }
    setFiles(selected);
    setResults({});
    setSubmitted(false);
    setError("");
  }
  async function process() {
    setBusy(true);
    setSubmitted(true);
    setError("");
    try {
      const form = new FormData();
      if (files.length === 1) {
        form.append("file", files[0]);
        const submission = await api<Submission>("/invoices/upload", {
          method: "POST",
          body: form,
        });
        setResults({ 0: { submission } });
        navigate("/runs/" + submission.run_id);
      } else {
        files.forEach((file) => form.append("files", file));
        const response = await api<{ items: Item[] }>("/invoices/batch", {
          method: "POST",
          body: form,
        });
        setResults(
          Object.fromEntries(response.items.map((item, i) => [i, item])),
        );
      }
    } catch (e) {
      // Retrying a network failure still passes through hash/identity protection.
      setResults(
        Object.fromEntries(
          files.map((_, i) => [
            i,
            { error: e instanceof Error ? e.message : String(e) },
          ]),
        ),
      );
    } finally {
      setBusy(false);
    }
  }
  async function retry(index: number) {
    const previous = results[index];
    setResults((old) => ({
      ...old,
      [index]: { ...previous, uploading: true, error: undefined },
    }));
    try {
      let submission: Submission;
      if (previous.submission) {
        submission = await api<Submission>(
          "/runs/" + previous.submission.run_id + "/retry",
          { method: "POST" },
        );
      } else {
        const form = new FormData();
        form.append("file", files[index]);
        submission = await api<Submission>("/invoices/upload", {
          method: "POST",
          body: form,
        });
      }
      setResults((old) => ({ ...old, [index]: { submission } }));
    } catch (e) {
      setResults((old) => ({
        ...old,
        [index]: {
          ...previous,
          error: e instanceof Error ? e.message : String(e),
          uploading: false,
        },
      }));
    }
  }
  return (
    <div className="batch-upload">
      <label
        className="dropzone"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          if (!processing) choose([...e.dataTransfer.files]);
        }}
      >
        <span className="upload-icon">
          <UploadCloud size={30} />
        </span>
        <strong>
          {files.length
            ? `${files.length} PDF${files.length === 1 ? "" : "s"} selected`
            : "Drop supplier invoices here"}
        </strong>
        <span>Browse one PDF or a batch of up to 10.</span>
        <small>Each file: PDF only | up to 10 MB | maximum 3 pages</small>
        <input
          aria-label="Invoice PDFs"
          type="file"
          multiple
          accept="application/pdf,.pdf"
          disabled={processing}
          onChange={(e) => choose([...(e.target.files || [])])}
        />
      </label>
      <ErrorBox error={error} />
      <button
        className="button full"
        disabled={!files.length || submitted || busy}
        onClick={() => void process()}
      >
        {busy ? (
          <Loader2 size={17} className="spin" />
        ) : (
          <UploadCloud size={17} />
        )}{" "}
        {busy
          ? "Uploading independent invoices..."
          : files.length > 1
            ? "Process All Invoices"
            : "Process invoice"}
      </button>
      {submitted && (
        <div role="status" aria-live="polite">
          <strong>
            {completed} of {files.length} invoices processed.
          </strong>
          <progress
            aria-label="Batch progress"
            value={completed}
            max={files.length}
            style={{ width: "100%" }}
          />
          <p>
            Successful (ready for approval): {summary("READY_FOR_APPROVAL")} ·
            Review required: {summary("NEEDS_REVIEW")} · Blocked:{" "}
            {summary("BLOCKED")} · Failed: {failed}
            {files.some((_, i) => linked(i)) && (
              <> · Linked: {files.filter((_, i) => linked(i)).length}</>
            )}
          </p>
          <small>
            Processing never approves invoices. Human approval is required.
            Linked duplicate files share the existing invoice.
          </small>
        </div>
      )}
      <div className="bulk-upload-list">
        {files.map((file, index) => {
          const item = results[index];
          const run = queries[index]?.data;
          const isFailed = !!item?.error || run?.status === "FAILED";
          const status = item?.uploading
            ? "PROCESSING"
            : isFailed
              ? "FAILED"
              : linked(index)
                ? "LINKED"
                : run?.status === "COMPLETED"
                  ? run.decision || "FAILED"
                  : run?.status === "RUNNING"
                    ? "PROCESSING"
                    : "PENDING";
          return (
            <div className="bulk-upload-item" key={index}>
              <div>
                <strong>{file.name}</strong>
                <small>{Math.ceil(file.size / 1024)} KB</small>
                <ErrorBox
                  error={item?.error || run?.error || queries[index]?.error}
                />
                {item?.message && <small>{item.message}</small>}
                {linked(index) && (
                  <small>
                    Linked to existing invoice; no additional payable
                    obligation.
                  </small>
                )}
              </div>
              <div>
                <Badge value={status} />
                {!submitted && (
                  <button
                    className="button secondary"
                    aria-label={`Remove ${file.name}`}
                    onClick={() => choose(files.filter((_, i) => i !== index))}
                  >
                    Remove
                  </button>
                )}
                {item?.submission && (
                  <>
                    <Link
                      className="text-link"
                      to={"/runs/" + item.submission.run_id}
                    >
                      Inspect execution
                    </Link>{" "}
                    <Link
                      className="text-link"
                      to={
                        "/invoices/" +
                        (run?.invoice_id || item.submission.invoice_id)
                      }
                    >
                      Open invoice
                    </Link>
                  </>
                )}
                {isFailed && (
                  <button
                    className="button secondary"
                    disabled={item?.uploading}
                    onClick={() => void retry(index)}
                  >
                    Retry {file.name}
                  </button>
                )}
                {queries[index]?.error && (
                  <button
                    className="button secondary"
                    onClick={() => void queries[index].refetch()}
                  >
                    Refresh status
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
