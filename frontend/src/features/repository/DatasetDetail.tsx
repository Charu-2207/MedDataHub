import { useCallback, useEffect, useState } from "react";
import {
  type DatasetSummary,
  type DatasetVersion,
  type UploadAccepted,
  type UserProfile,
  apiClient,
} from "../../api/client";
import { AccessPanel } from "./AccessPanel";
import { ColumnsPanel } from "./ColumnsPanel";
import { MetadataPanel } from "./MetadataPanel";
import { PreviewPanel } from "./PreviewPanel";
import { VersionPanel } from "./VersionPanel";
import { Badge, Card, EmptyState, Notice, describeError } from "./ui";

type DetailTab = "overview" | "preview" | "columns" | "versions" | "access";

const TABS: { key: DetailTab; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "preview", label: "Preview" },
  { key: "columns", label: "Columns" },
  { key: "versions", label: "Versions" },
  { key: "access", label: "Access" },
];

interface DatasetDetailProps {
  datasetId: string;
  user: UserProfile;
  onListChanged: () => void;
}

export function DatasetDetail({ datasetId, user, onListChanged }: DatasetDetailProps) {
  const [dataset, setDataset] = useState<DatasetSummary | null>(null);
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [tab, setTab] = useState<DetailTab>("overview");
  const [showVersionUpload, setShowVersionUpload] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);

  const refresh = useCallback(() => setRefreshToken((value) => value + 1), []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([apiClient.getDataset(datasetId), apiClient.listVersions(datasetId)])
      .then(([detail, history]) => {
        if (!active) return;
        setDataset(detail);
        setVersions(history);
      })
      .catch((err) => {
        if (active) setError(describeError(err, "Dataset details could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId, refreshToken]);

  useEffect(() => {
    if (versions.length === 0) {
      setSelectedVersionId(null);
      return;
    }
    setSelectedVersionId((previous) => {
      if (previous && versions.some((version) => version.id === previous)) return previous;
      const latest = dataset?.latest_version_id;
      if (latest && versions.some((version) => version.id === latest)) return latest;
      return versions[0].id;
    });
  }, [versions, dataset?.latest_version_id]);

  const canEdit = Boolean(
    dataset &&
      (user.role === "admin" ||
        dataset.effective_permission === "owner" ||
        dataset.effective_permission === "editor")
  );
  const canManage = Boolean(dataset && (user.role === "admin" || dataset.owner_id === user.id));
  const selectedVersion = versions.find((version) => version.id === selectedVersionId) ?? null;

  function handleUpdated(updated: DatasetSummary) {
    setDataset(updated);
    onListChanged();
    if (updated.is_archived) {
      setVersions([]);
      setSelectedVersionId(null);
    } else {
      refresh();
    }
  }

  function handleImported(accepted: UploadAccepted) {
    setShowVersionUpload(false);
    setSelectedVersionId(accepted.version_id);
    setTab("preview");
    refresh();
    onListChanged();
  }

  if (loading && !dataset) {
    return <Card title="Dataset" description="Loading repository record..."><p className="text-sm text-slate-500">Loading...</p></Card>;
  }

  if (error && !dataset) {
    return (
      <Card title="Dataset" description="Repository record">
        <Notice kind="error">{error}</Notice>
      </Card>
    );
  }

  if (!dataset) {
    return <EmptyState title="Dataset unavailable" description="Select a dataset from the repository list." />;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-bold text-slate-900">{dataset.title}</h2>
            <Badge>{dataset.medical_domain}</Badge>
            <Badge>{dataset.effective_permission}</Badge>
            {dataset.is_archived && <Badge>archived</Badge>}
          </div>
          <p className="mt-1 max-w-3xl text-sm text-slate-600">{dataset.description}</p>
        </div>
      </div>

      {error && <Notice kind="error">{error}</Notice>}

      <div className="flex flex-wrap gap-1 rounded-lg border border-slate-200 bg-white p-1">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setTab(item.key)}
            className={`rounded-md px-3 py-2 text-xs font-medium transition ${
              tab === item.key ? "bg-teal-50 text-teal-800" : "text-slate-600 hover:bg-slate-50"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <MetadataPanel
          dataset={dataset}
          canEdit={canEdit}
          canManage={canManage}
          onUpdated={handleUpdated}
        />
      )}
      {tab === "preview" && <PreviewPanel datasetId={dataset.id} version={selectedVersion} />}
      {tab === "columns" && (
        <ColumnsPanel datasetId={dataset.id} versionId={selectedVersion?.id ?? null} canEdit={canEdit} />
      )}
      {tab === "versions" && (
        <VersionPanel
          datasetId={dataset.id}
          versions={versions}
          selectedVersionId={selectedVersionId}
          canEdit={canEdit}
          canManage={canManage}
          showUpload={showVersionUpload}
          onToggleUpload={() => setShowVersionUpload((value) => !value)}
          onSelect={setSelectedVersionId}
          onImported={handleImported}
        />
      )}
      {tab === "access" && <AccessPanel datasetId={dataset.id} canManage={canManage} />}
    </div>
  );
}
