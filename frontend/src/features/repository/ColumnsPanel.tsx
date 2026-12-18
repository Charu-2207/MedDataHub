import { useEffect, useState } from "react";
import { type ColumnProfile, type SemanticRole, apiClient } from "../../api/client";
import {
  Badge,
  Card,
  EmptyState,
  Notice,
  SEMANTIC_ROLE_OPTIONS,
  buttonClass,
  describeError,
  inputClass,
} from "./ui";

interface ColumnsPanelProps {
  datasetId: string;
  versionId: string | null;
  canEdit: boolean;
}

interface DraftState {
  role: string;
  unit: string;
  saving: boolean;
  message: string | null;
}

function initialDraft(column: ColumnProfile): DraftState {
  return {
    role: column.semantic_role ?? "",
    unit: column.unit ?? "",
    saving: false,
    message: null,
  };
}

function renderStatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number" && Number.isFinite(value)) return String(Number(value.toFixed(4)));
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function ColumnsPanel({ datasetId, versionId, canEdit }: ColumnsPanelProps) {
  const [columns, setColumns] = useState<ColumnProfile[]>([]);
  const [drafts, setDrafts] = useState<Record<string, DraftState>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!versionId) {
      setColumns([]);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    apiClient
      .listColumns(datasetId, versionId)
      .then((data) => {
        if (!active) return;
        setColumns(data);
        setDrafts(Object.fromEntries(data.map((column) => [column.id, initialDraft(column)])));
      })
      .catch((err) => {
        if (active) setError(describeError(err, "Column profiles could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId, versionId]);

  function updateDraft(columnId: string, patch: Partial<DraftState>) {
    setDrafts((prev) => ({
      ...prev,
      [columnId]: { ...(prev[columnId] ?? { role: "", unit: "", saving: false, message: null }), ...patch },
    }));
  }

  async function save(column: ColumnProfile) {
    const draft = drafts[column.id];
    if (!draft) return;
    updateDraft(column.id, { saving: true, message: null });
    try {
      const updated = await apiClient.updateColumnRole(datasetId, column.id, {
        semantic_role: (draft.role || null) as SemanticRole | null,
        unit: draft.unit.trim() || null,
      });
      setColumns((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      updateDraft(column.id, { saving: false, message: "Saved" });
    } catch (err) {
      updateDraft(column.id, {
        saving: false,
        message: describeError(err, "Column update failed."),
      });
    }
  }

  return (
    <Card
      title="Dynamic column profile"
      description="Types and aggregate statistics are inferred from the source. Semantic roles and units are user-owned labels."
    >
      {error && (
        <div className="mb-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {loading && <p className="text-sm text-slate-500">Loading column profiles...</p>}
      {!loading && columns.length === 0 && (
        <EmptyState
          title="No column profiles yet"
          description="Profiling runs after upload. If the job is still queued, check the version list and try again shortly."
        />
      )}

      <div className="space-y-3">
        {columns.map((column) => {
          const draft = drafts[column.id] ?? initialDraft(column);
          const baseRoles: string[] = [...SEMANTIC_ROLE_OPTIONS];
          const roleOptions =
            draft.role && !baseRoles.includes(draft.role)
              ? [draft.role, ...baseRoles]
              : baseRoles;
          return (
            <div key={column.id} className="rounded-lg border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-semibold text-slate-900">{column.original_name}</p>
                  <p className="text-xs text-slate-500">Normalized: {column.normalized_name}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Badge>{column.inferred_dtype}</Badge>
                  <Badge>{column.null_percentage.toFixed(1)}% null</Badge>
                  <Badge>{column.unique_count} unique</Badge>
                </div>
              </div>

              <div className="mt-3 grid gap-3 md:grid-cols-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600">Semantic role</label>
                  <select
                    disabled={!canEdit || draft.saving}
                    value={draft.role}
                    onChange={(event) => updateDraft(column.id, { role: event.target.value })}
                    className={inputClass}
                  >
                    <option value="">unset</option>
                    {roleOptions.map((role) => (
                      <option key={role} value={role}>
                        {role}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600">Unit</label>
                  <input
                    disabled={!canEdit || draft.saving}
                    value={draft.unit}
                    onChange={(event) => updateDraft(column.id, { unit: event.target.value })}
                    className={inputClass}
                    placeholder="years, mg/dL, ..."
                  />
                </div>
                <div className="flex items-end">
                  {canEdit && (
                    <button
                      type="button"
                      onClick={() => save(column)}
                      disabled={draft.saving}
                      className={buttonClass}
                    >
                      {draft.saving ? "Saving..." : "Save label"}
                    </button>
                  )}
                </div>
              </div>

              {draft.message && (
                <p
                  className={`mt-2 text-xs ${
                    draft.message === "Saved" ? "text-emerald-700" : "text-red-700"
                  }`}
                >
                  {draft.message}
                </p>
              )}

              <div className="mt-3 rounded-md bg-slate-50 px-3 py-2">
                <p className="text-xs font-medium text-slate-600">Aggregate statistics</p>
                <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
                  {Object.entries(column.summary_stats).map(([key, value]) => (
                    <span key={key}>
                      {key}: <span className="font-medium text-slate-700">{renderStatValue(value)}</span>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
