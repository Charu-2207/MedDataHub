import { useEffect, useState, type FormEvent } from "react";
import {
  type DatasetMetadata,
  type DatasetMetadataInput,
  type DatasetSummary,
  apiClient,
} from "../../api/client";
import {
  Badge,
  Card,
  Notice,
  buttonClass,
  describeError,
  formatDate,
  inputClass,
  secondaryButtonClass,
} from "./ui";

type MetadataForm = { [K in keyof DatasetMetadata]: string };

interface FieldDefinition {
  key: keyof MetadataForm;
  label: string;
  required?: boolean;
  textarea?: boolean;
}

const FIELDS: FieldDefinition[] = [
  { key: "title", label: "Title", required: true },
  { key: "description", label: "Description", required: true, textarea: true },
  { key: "medical_domain", label: "Medical domain", required: true },
  { key: "dataset_source", label: "Dataset source" },
  { key: "source_url", label: "Source URL" },
  { key: "collection_period", label: "Collection period" },
  { key: "population_description", label: "Population description", textarea: true },
  { key: "country_or_region", label: "Country or region" },
  { key: "intended_use", label: "Intended use", textarea: true },
  { key: "target_variable", label: "Target variable" },
  { key: "prediction_task", label: "Prediction task" },
  { key: "license_restrictions", label: "License restrictions", textarea: true },
  { key: "notes", label: "Notes", textarea: true },
];

function toForm(dataset: DatasetSummary): MetadataForm {
  return {
    title: dataset.title ?? "",
    description: dataset.description ?? "",
    medical_domain: dataset.medical_domain ?? "",
    dataset_source: dataset.dataset_source ?? "",
    source_url: dataset.source_url ?? "",
    collection_period: dataset.collection_period ?? "",
    population_description: dataset.population_description ?? "",
    country_or_region: dataset.country_or_region ?? "",
    intended_use: dataset.intended_use ?? "",
    target_variable: dataset.target_variable ?? "",
    prediction_task: dataset.prediction_task ?? "",
    license_restrictions: dataset.license_restrictions ?? "",
    notes: dataset.notes ?? "",
  };
}

function toPayload(form: MetadataForm): DatasetMetadataInput {
  return {
    title: form.title.trim(),
    description: form.description.trim(),
    medical_domain: form.medical_domain.trim(),
    dataset_source: form.dataset_source.trim() || null,
    source_url: form.source_url.trim() || null,
    collection_period: form.collection_period.trim() || null,
    population_description: form.population_description.trim() || null,
    country_or_region: form.country_or_region.trim() || null,
    intended_use: form.intended_use.trim() || null,
    target_variable: form.target_variable.trim() || null,
    prediction_task: form.prediction_task.trim() || null,
    license_restrictions: form.license_restrictions.trim() || null,
    notes: form.notes.trim() || null,
  };
}

interface MetadataPanelProps {
  dataset: DatasetSummary;
  canEdit: boolean;
  canManage: boolean;
  onUpdated: (dataset: DatasetSummary) => void;
}

export function MetadataPanel({ dataset, canEdit, canManage, onUpdated }: MetadataPanelProps) {
  const [form, setForm] = useState<MetadataForm>(() => toForm(dataset));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setForm(toForm(dataset));
    setError(null);
  }, [dataset.id, dataset.updated_at]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.updateDataset(dataset.id, toPayload(form));
      onUpdated(updated);
    } catch (err) {
      setError(describeError(err, "Metadata update failed."));
    } finally {
      setBusy(false);
    }
  }

  async function toggleArchive() {
    setBusy(true);
    setError(null);
    try {
      const updated = dataset.is_archived
        ? await apiClient.unarchiveDataset(dataset.id)
        : await apiClient.archiveDataset(dataset.id);
      onUpdated(updated);
    } catch (err) {
      setError(describeError(err, "Archive operation failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Dataset metadata"
      description="Descriptive fields are editable. Source files, schemas, and version history are immutable."
      actions={
        <>
          <Badge>{dataset.effective_permission}</Badge>
          {dataset.is_archived && <Badge>archived</Badge>}
          {canManage && (
            <button type="button" onClick={toggleArchive} disabled={busy} className={secondaryButtonClass}>
              {dataset.is_archived ? "Restore dataset" : "Archive dataset"}
            </button>
          )}
        </>
      }
    >
      <div className="mb-4 grid gap-2 text-xs text-slate-500 sm:grid-cols-3">
        <span>Created: {formatDate(dataset.created_at)}</span>
        <span>Updated: {formatDate(dataset.updated_at)}</span>
        <span>Versions: {dataset.version_count}</span>
      </div>

      {dataset.is_archived && (
        <div className="mb-4">
          <Notice>This dataset is archived. Owners can restore it without deleting any data.</Notice>
        </div>
      )}

      {!canEdit && (
        <div className="mb-4">
          <Notice>Your access is read-only. Editors and owners may update descriptive metadata.</Notice>
        </div>
      )}

      {error && (
        <div className="mb-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}

      <form onSubmit={handleSubmit} className="grid gap-4 md:grid-cols-2">
        {FIELDS.map((field) => (
          <div key={field.key} className={field.textarea || field.key === "description" ? "md:col-span-2" : ""}>
            <label className="block text-sm font-medium text-slate-700">
              {field.label}
              {field.required && <span className="ml-0.5 text-red-600">*</span>}
            </label>
            {field.textarea ? (
              <textarea
                rows={2}
                required={field.required}
                disabled={!canEdit || busy}
                value={form[field.key]}
                onChange={(event) => setForm((prev) => ({ ...prev, [field.key]: event.target.value }))}
                className={inputClass}
              />
            ) : (
              <input
                type={field.key === "source_url" ? "url" : "text"}
                required={field.required}
                disabled={!canEdit || busy}
                value={form[field.key]}
                onChange={(event) => setForm((prev) => ({ ...prev, [field.key]: event.target.value }))}
                className={inputClass}
              />
            )}
          </div>
        ))}
        {canEdit && (
          <div className="md:col-span-2">
            <button type="submit" disabled={busy} className={buttonClass}>
              {busy ? "Saving..." : "Save metadata"}
            </button>
          </div>
        )}
      </form>
    </Card>
  );
}
