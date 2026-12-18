import { useEffect, useState } from "react";
import { type DatasetVersion, type PreviewData, apiClient } from "../../api/client";
import {
  Badge,
  Card,
  EmptyState,
  Notice,
  buttonClass,
  describeError,
  downloadOriginal,
  formatBytes,
  formatDate,
  secondaryButtonClass,
} from "./ui";

const PAGE_SIZE = 20;

interface PreviewPanelProps {
  datasetId: string;
  version: DatasetVersion | null;
}

export function PreviewPanel({ datasetId, version }: PreviewPanelProps) {
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    setOffset(0);
    setPreview(null);
  }, [version?.id]);

  useEffect(() => {
    if (!version) return;
    let active = true;
    setLoading(true);
    setError(null);
    apiClient
      .previewVersion(datasetId, version.id, offset, PAGE_SIZE)
      .then((data) => {
        if (active) setPreview(data);
      })
      .catch((err) => {
        if (active) setError(describeError(err, "Preview could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId, version, offset]);

  async function handleDownload() {
    if (!version) return;
    setDownloading(true);
    setError(null);
    try {
      await downloadOriginal(datasetId, version);
    } catch (err) {
      setError(describeError(err, "Download failed."));
    } finally {
      setDownloading(false);
    }
  }

  if (!version) {
    return <EmptyState title="No version to preview" description="Upload a raw file to create the first immutable version." />;
  }

  return (
    <Card
      title="Data preview"
      description="Bounded preview of authorized data. Formula-like cells are neutralized and no cell values are logged."
      actions={
        <>
          <Badge>{version.version_tag}</Badge>
          <Badge>{version.file_format.toUpperCase()}</Badge>
          <button
            type="button"
            onClick={handleDownload}
            disabled={downloading}
            className={secondaryButtonClass}
          >
            {downloading ? "Preparing..." : "Download original"}
          </button>
        </>
      }
    >
      <div className="mb-4 grid gap-2 text-xs text-slate-500 sm:grid-cols-4">
        <span>Rows: {version.row_count ?? "profiling pending"}</span>
        <span>Columns: {version.column_count ?? "profiling pending"}</span>
        <span>Size: {formatBytes(version.file_size_bytes)}</span>
        <span>Uploaded: {formatDate(version.created_at)}</span>
      </div>

      {error && (
        <div className="mb-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}

      {loading && <p className="text-sm text-slate-500">Loading preview...</p>}

      {!loading && preview && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <Badge>{preview.source}</Badge>
            <span>
              Rows {preview.offset + 1}–{preview.offset + preview.rows.length} of {preview.total_rows}
            </span>
          </div>
          {preview.rows.length === 0 ? (
            <EmptyState title="No rows in this version" description="The profiled file contains headers but no data rows." />
          ) : (
            <div className="max-h-[28rem] overflow-auto rounded-lg border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="sticky top-0 bg-slate-50">
                  <tr>
                    {preview.columns.map((column, index) => (
                      <th key={`${column}-${index}`} className="whitespace-nowrap px-3 py-2 font-semibold text-slate-700">
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {preview.rows.map((row, rowIndex) => (
                    <tr key={rowIndex}>
                      {row.map((cell, cellIndex) => (
                        <td key={cellIndex} className="max-w-xs truncate px-3 py-2 text-slate-600">
                          {cell === null ? <span className="text-slate-400">—</span> : cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="mt-4 flex items-center gap-2">
            <button
              type="button"
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0}
              className={secondaryButtonClass}
            >
              Previous
            </button>
            <button
              type="button"
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={!preview.truncated}
              className={buttonClass}
            >
              Next
            </button>
          </div>
        </>
      )}
    </Card>
  );
}
