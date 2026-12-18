import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  type DatasetMetadataInput,
  type UploadAccepted,
  type UploadInspection,
  apiClient,
} from "../../api/client";
import { useJobStatus } from "./useJobStatus";
import {
  Badge,
  Card,
  Notice,
  buttonClass,
  describeError,
  formatBytes,
  inputClass,
  secondaryButtonClass,
} from "./ui";

interface UploadPanelProps {
  datasetId?: string;
  onImported: (accepted: UploadAccepted) => void;
  onCancel?: () => void;
}

export function UploadPanel({ datasetId, onImported, onCancel }: UploadPanelProps) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [medicalDomain, setMedicalDomain] = useState("");
  const [datasetSource, setDatasetSource] = useState("");
  const [notes, setNotes] = useState("");
  const [headerRow, setHeaderRow] = useState("0");
  const [sheetName, setSheetName] = useState("");
  const [inspection, setInspection] = useState<UploadInspection | null>(null);
  const [accepted, setAccepted] = useState<UploadAccepted | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const notified = useRef<string | null>(null);
  const { job, error: jobError } = useJobStatus(accepted?.job_id ?? null);

  useEffect(() => {
    if (!accepted || !job || job.id !== accepted.job_id) return;
    if (job.status !== "completed" && job.status !== "failed") return;
    if (notified.current === job.id) return;
    notified.current = job.id;
    onImported(accepted);
  }, [accepted, job, onImported]);

  async function handleInspect() {
    if (!file) {
      setError("Select a CSV or Excel file first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const row = Number(headerRow);
      const result = await apiClient.inspectUpload(file, sheetName || undefined, row);
      setInspection(result);
      setSheetName(result.sheet_name || result.default_sheet || "");
    } catch (err) {
      setError(describeError(err, "Upload inspection failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Select a CSV or Excel file first.");
      return;
    }
    if (!datasetId && (!title.trim() || !description.trim() || !medicalDomain.trim())) {
      setError("Title, description, and medical domain are required for a new dataset.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const row = Number(headerRow);
      const metadata: DatasetMetadataInput = {
        title: title.trim(),
        description: description.trim(),
        medical_domain: medicalDomain.trim(),
        dataset_source: datasetSource.trim() || null,
        notes: notes.trim() || null,
      };
      const result = datasetId
        ? await apiClient.uploadVersion(datasetId, file, sheetName || undefined, row)
        : await apiClient.uploadDataset(file, metadata, sheetName || undefined, row);
      setAccepted(result);
    } catch (err) {
      setError(describeError(err, "Upload failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={datasetId ? "Add raw dataset version" : "Upload a medical dataset"}
      description={
        datasetId
          ? "The original file is stored immutably. Profiling starts in the background."
          : "Provide descriptive metadata and a CSV/Excel file. Originals are never overwritten."
      }
      actions={onCancel && (
        <button type="button" onClick={onCancel} className={secondaryButtonClass}>
          Close
        </button>
      )}
    >
      <form onSubmit={handleSubmit} className="space-y-5">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wide text-slate-500">
              Source file
            </label>
            <input
              type="file"
              accept=".csv,.xlsx,.xls"
              onChange={(event) => {
                const selected = event.target.files?.[0] ?? null;
                setInspection(null);
                setAccepted(null);
                setSheetName("");
                setError(null);
                notified.current = null;
                setFile(selected);
              }}
              className="mt-2 block w-full text-xs text-slate-600 file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-xs file:font-medium file:text-slate-700"
            />
            {file && <p className="mt-1 text-xs text-slate-500">{formatBytes(file.size)}</p>}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-500">
                Header row
              </label>
              <input
                type="number"
                min={0}
                max={1000}
                value={headerRow}
                onChange={(event) => setHeaderRow(event.target.value)}
                className={inputClass}
              />
            </div>
            <div className="flex items-end">
              <button
                type="button"
                onClick={handleInspect}
                disabled={busy || !file}
                className={`${secondaryButtonClass} w-full`}
              >
                Inspect headers
              </button>
            </div>
          </div>
        </div>

        {inspection && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge>{inspection.file_format.toUpperCase()}</Badge>
              <Badge>{inspection.column_count} columns</Badge>
              <span className="text-xs text-slate-600">
                {inspection.sheet_names.length > 1 ? "Multiple sheets detected" : "Single sheet"}
              </span>
            </div>
            {inspection.sheet_names.length > 0 && (
              <div className="mt-3">
                <label className="block text-xs font-medium text-slate-700">Sheet</label>
                <select
                  value={sheetName}
                  onChange={(event) => setSheetName(event.target.value)}
                  className={inputClass}
                >
                  {inspection.sheet_names.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <p className="mt-3 text-xs font-medium text-slate-700">Detected headers</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {inspection.headers.slice(0, 30).map((header, index) => (
                <span
                  key={`${header}-${index}`}
                  className="rounded bg-white px-2 py-1 text-xs text-slate-600 ring-1 ring-slate-200"
                >
                  {header || `column_${index + 1}`}
                </span>
              ))}
              {inspection.headers.length > 30 && (
                <span className="px-2 py-1 text-xs text-slate-500">
                  +{inspection.headers.length - 30} more
                </span>
              )}
            </div>
          </div>
        )}

        {!datasetId && (
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="block text-sm font-medium text-slate-700">Title</label>
              <input
                required
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                className={inputClass}
                placeholder="Cardiac cohort 2024"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700">Medical domain</label>
              <input
                required
                value={medicalDomain}
                onChange={(event) => setMedicalDomain(event.target.value)}
                className={inputClass}
                placeholder="cardiology"
              />
            </div>
            <div className="md:col-span-2">
              <label className="block text-sm font-medium text-slate-700">Description</label>
              <textarea
                required
                rows={3}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                className={inputClass}
                placeholder="De-identified cohort, intended use, and collection context."
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700">Source (optional)</label>
              <input
                value={datasetSource}
                onChange={(event) => setDatasetSource(event.target.value)}
                className={inputClass}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700">Notes (optional)</label>
              <input
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                className={inputClass}
              />
            </div>
          </div>
        )}

        {error && <Notice kind="error">{error}</Notice>}
        {jobError && <Notice kind="error">{jobError}</Notice>}

        {accepted && (
          <Notice kind="success">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                Version staged successfully.{" "}
                {job ? `Profiling status: ${job.status} (${job.progress_pct}%).` : "Polling job status..."}
              </span>
              <Badge>{accepted.status}</Badge>
            </div>
            {job?.error_message && <p className="mt-1 text-xs">{job.error_message}</p>}
          </Notice>
        )}

        <div className="flex flex-wrap gap-2">
          <button type="submit" disabled={busy || !file} className={buttonClass}>
            {busy ? "Working..." : datasetId ? "Queue new version" : "Upload dataset"}
          </button>
          {accepted && (
            <button
              type="button"
              onClick={() => onImported(accepted)}
              className={secondaryButtonClass}
            >
              Refresh repository
            </button>
          )}
        </div>
      </form>
    </Card>
  );
}
