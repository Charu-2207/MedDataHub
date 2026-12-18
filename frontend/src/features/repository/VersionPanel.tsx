import { type DatasetVersion, type UploadAccepted } from "../../api/client";
import { UploadPanel } from "./UploadPanel";
import {
  Badge,
  Card,
  EmptyState,
  buttonClass,
  describeError,
  downloadOriginal,
  formatBytes,
  formatDate,
  secondaryButtonClass,
} from "./ui";

interface VersionPanelProps {
  datasetId: string;
  versions: DatasetVersion[];
  selectedVersionId: string | null;
  canEdit: boolean;
  canManage: boolean;
  showUpload: boolean;
  onToggleUpload: () => void;
  onSelect: (versionId: string) => void;
  onImported: (accepted: UploadAccepted) => void;
}

export function VersionPanel({
  datasetId,
  versions,
  selectedVersionId,
  canEdit,
  canManage,
  showUpload,
  onToggleUpload,
  onSelect,
  onImported,
}: VersionPanelProps) {
  async function handleDownload(version: DatasetVersion) {
    try {
      await downloadOriginal(datasetId, version);
    } catch (err) {
      window.alert(describeError(err, "Download failed."));
    }
  }

  return (
    <div className="space-y-5">
      <Card
        title="Version history"
        description="Every upload creates a new immutable version. Prior files and checksums remain available."
        actions={
          canEdit && (
            <button type="button" onClick={onToggleUpload} className={secondaryButtonClass}>
              {showUpload ? "Hide upload" : "Add version"}
            </button>
          )
        }
      >
        {!canManage && (
          <p className="mb-3 text-xs text-slate-500">
            Read-only access: you can inspect and download versions but cannot add new ones without editor permission.
          </p>
        )}
        {versions.length === 0 ? (
          <EmptyState
            title="No versions yet"
            description="Upload a raw CSV or Excel file to create version 1."
          />
        ) : (
          <div className="space-y-3">
            {versions.map((version) => {
              const selected = version.id === selectedVersionId;
              return (
                <div
                  key={version.id}
                  className={`rounded-lg border p-4 ${
                    selected ? "border-teal-300 bg-teal-50/40" : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">{version.version_tag}</span>
                        <Badge>{version.origin_type}</Badge>
                        <Badge>{version.file_format.toUpperCase()}</Badge>
                        {version.has_parquet_cache && <Badge>parquet cache</Badge>}
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        {version.original_filename} · {formatBytes(version.file_size_bytes)} · uploaded{" "}
                        {formatDate(version.created_at)}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        Rows: {version.row_count ?? "pending"} · Columns: {version.column_count ?? "pending"} ·
                        Sheet: {version.sheet_name ?? "default"} · Header row: {version.header_row}
                      </p>
                      <p className="mt-1 truncate font-mono text-[11px] text-slate-400">
                        SHA-256: {version.sha256_checksum}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => onSelect(version.id)}
                        className={selected ? buttonClass : secondaryButtonClass}
                      >
                        {selected ? "Selected" : "Inspect"}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDownload(version)}
                        className={secondaryButtonClass}
                      >
                        Download original
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {showUpload && canEdit && (
        <UploadPanel datasetId={datasetId} onImported={onImported} onCancel={onToggleUpload} />
      )}
    </div>
  );
}
