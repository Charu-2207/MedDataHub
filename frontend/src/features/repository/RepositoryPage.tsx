import { useEffect, useState, type FormEvent } from "react";
import { type DatasetSummary, type UploadAccepted, type UserProfile, apiClient } from "../../api/client";
import { DatasetDetail } from "./DatasetDetail";
import { UploadPanel } from "./UploadPanel";
import {
  Badge,
  Card,
  EmptyState,
  Notice,
  buttonClass,
  describeError,
  formatDate,
  inputClass,
} from "./ui";

interface RepositoryPageProps {
  user: UserProfile;
}

export function RepositoryPage({ user }: RepositoryPageProps) {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showUpload, setShowUpload] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    apiClient
      .listDatasets({ search: search || undefined, includeArchived })
      .then((data) => {
        if (!active) return;
        setDatasets(data);
        setSelectedId((current) => (current && data.some((item) => item.id === current) ? current : null));
      })
      .catch((err) => {
        if (active) setError(describeError(err, "Repository datasets could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [search, includeArchived, refreshToken]);

  function handleSearch(event: FormEvent) {
    event.preventDefault();
    setSearch(searchInput.trim());
  }

  function handleImported(accepted: UploadAccepted) {
    setShowUpload(false);
    setSelectedId(accepted.dataset_id);
    setRefreshToken((value) => value + 1);
  }

  function handleListChanged() {
    setRefreshToken((value) => value + 1);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Dataset Repository</h2>
          <p className="mt-1 text-sm text-slate-600">
            Immutable medical datasets with version history, dynamic schemas, and researcher access control.
          </p>
        </div>
        <button type="button" onClick={() => setShowUpload((value) => !value)} className={buttonClass}>
          {showUpload ? "Close upload" : "Upload dataset"}
        </button>
      </div>

      {showUpload && (
        <UploadPanel onImported={handleImported} onCancel={() => setShowUpload(false)} />
      )}

      <Card
        title="Accessible datasets"
        description="Only datasets you own or that have been explicitly shared with you are listed."
        actions={
          <form onSubmit={handleSearch} className="flex flex-wrap items-end gap-2">
            <div>
              <input
                value={searchInput}
                onChange={(event) => setSearchInput(event.target.value)}
                placeholder="Search title or description"
                className={`${inputClass} w-56`}
              />
            </div>
            <button type="submit" className={buttonClass}>
              Search
            </button>
            <label className="flex items-center gap-2 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={includeArchived}
                onChange={(event) => setIncludeArchived(event.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-teal-700"
              />
              Include archived
            </label>
          </form>
        }
      >
        {error && (
          <div className="mb-4">
            <Notice kind="error">{error}</Notice>
          </div>
        )}
        {loading && <p className="text-sm text-slate-500">Loading datasets...</p>}
        {!loading && datasets.length === 0 && (
          <EmptyState
            title="No accessible datasets"
            description="Upload a dataset or ask a collaborator to grant you viewer or editor access."
          />
        )}
        <div className="space-y-2">
          {datasets.map((dataset) => (
            <button
              key={dataset.id}
              type="button"
              onClick={() => setSelectedId(dataset.id)}
              className={`w-full rounded-lg border px-4 py-3 text-left transition ${
                selectedId === dataset.id
                  ? "border-teal-300 bg-teal-50/40"
                  : "border-slate-200 bg-white hover:bg-slate-50"
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900">{dataset.title}</span>
                    <Badge>{dataset.medical_domain}</Badge>
                    <Badge>{dataset.effective_permission}</Badge>
                    {dataset.is_archived && <Badge>archived</Badge>}
                  </div>
                  <p className="mt-1 line-clamp-2 max-w-3xl text-xs text-slate-600">
                    {dataset.description}
                  </p>
                  <p className="mt-1 text-xs text-slate-400">
                    {dataset.version_count} version(s) · updated {formatDate(dataset.updated_at)}
                  </p>
                </div>
                <span className="text-xs font-medium text-teal-700">
                  {selectedId === dataset.id ? "Opened" : "Open"} →
                </span>
              </div>
            </button>
          ))}
        </div>
      </Card>

      {selectedId ? (
        <DatasetDetail datasetId={selectedId} user={user} onListChanged={handleListChanged} />
      ) : (
        <EmptyState
          title="Select a dataset to view details"
          description="Metadata editing, previews, column profiles, version downloads, and sharing appear here."
        />
      )}
    </div>
  );
}
