export interface ApiError {
  code: string;
  message: string;
  details?: unknown;
}

export interface ApiResponse<T> {
  data: T | null;
  meta: {
    request_id?: string;
    timestamp?: string;
    total?: number;
    limit?: number;
    offset?: number;
    [key: string]: unknown;
  };
  error: ApiError | null;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  institution: string | null;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthTokenData {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface HealthData {
  status: string;
  database: string;
}

export interface DatasetMetadata {
  title: string;
  description: string;
  medical_domain: string;
  dataset_source: string | null;
  source_url: string | null;
  collection_period: string | null;
  population_description: string | null;
  country_or_region: string | null;
  intended_use: string | null;
  target_variable: string | null;
  prediction_task: string | null;
  license_restrictions: string | null;
  notes: string | null;
}

export type DatasetMetadataInput = Partial<DatasetMetadata> & Pick<
  DatasetMetadata,
  "title" | "description" | "medical_domain"
>;

export interface DatasetSummary extends DatasetMetadata {
  id: string;
  owner_id: string;
  latest_version_id: string | null;
  is_archived: boolean;
  version_count: number;
  effective_permission: string;
  created_at: string;
  updated_at: string;
}

export interface DatasetVersion {
  id: string;
  dataset_id: string;
  parent_version_id: string | null;
  version_number: number;
  version_tag: string;
  origin_type: string;
  original_filename: string;
  file_format: string;
  sheet_name: string | null;
  header_row: number;
  raw_storage_uri: string | null;
  has_parquet_cache: boolean;
  sha256_checksum: string;
  file_size_bytes: number;
  row_count: number | null;
  column_count: number | null;
  created_by: string;
  created_at: string;
}

export interface ColumnProfile {
  id: string;
  version_id: string;
  column_index: number;
  original_name: string;
  normalized_name: string;
  inferred_dtype: string;
  semantic_role: string | null;
  unit: string | null;
  null_count: number;
  null_percentage: number;
  unique_count: number;
  summary_stats: Record<string, unknown>;
}

export interface DatasetPermission {
  id: string;
  dataset_id: string;
  user_id: string;
  user_email: string | null;
  permission: "viewer" | "editor" | string;
  granted_by: string;
  granted_at: string;
}

export interface PreviewData {
  dataset_id: string;
  version_id: string;
  columns: string[];
  rows: (string | null)[][];
  offset: number;
  limit: number;
  total_rows: number;
  truncated: boolean;
  source: string;
}

export interface UploadInspection {
  file_format: string;
  sheet_names: string[];
  default_sheet: string | null;
  sheet_name: string | null;
  header_row: number;
  headers: string[];
  column_count: number;
}

export interface UploadAccepted {
  dataset_id: string;
  version_id: string;
  job_id: string;
  status: string;
  message: string;
}

export interface JobStatusData {
  id: string;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed" | string;
  progress_pct: number;
  dataset_id: string | null;
  version_id: string | null;
  result_entity_id: string | null;
  result_summary: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export type PermissionValue = "viewer" | "editor";
export type SemanticRole =
  | "identifier"
  | "age"
  | "sex"
  | "gender"
  | "date"
  | "target"
  | "feature"
  | "demographic"
  | "measurement"
  | "free_text"
  | "unknown";

const TOKEN_STORAGE_KEY = "meddatahub_access_token";
const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export class ApiClientError extends Error {
  code: string;
  status: number;

  constructor(message: string, code = "api_error", status = 500) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const json = (await response.json()) as ApiResponse<T>;

  if (!response.ok || json.error) {
    throw new ApiClientError(
      json.error?.message || `Request failed with status ${response.status}`,
      json.error?.code || "http_error",
      response.status
    );
  }

  if (json.data === null) {
    throw new ApiClientError("Server returned empty data payload.", "empty_payload", response.status);
  }

  return json.data;
}

async function requestBlob(path: string): Promise<Blob> {
  const token = getStoredToken();
  const headers = new Headers();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(`${API_BASE}${path}`, { headers });
  if (!response.ok) {
    let message = `Download failed with status ${response.status}`;
    try {
      const json = (await response.json()) as ApiResponse<unknown>;
      message = json.error?.message || message;
    } catch {
      // Non-JSON error responses keep the generic message.
    }
    throw new ApiClientError(message, "download_failed", response.status);
  }
  return response.blob();
}

interface DatasetListParams {
  includeArchived?: boolean;
  search?: string;
  medicalDomain?: string;
}

function datasetQuery(params: DatasetListParams): string {
  const query = new URLSearchParams();
  if (params.includeArchived) query.set("include_archived", "true");
  if (params.search) query.set("search", params.search);
  if (params.medicalDomain) query.set("medical_domain", params.medicalDomain);
  const text = query.toString();
  return text ? `?${text}` : "";
}

export const apiClient = {
  health: () => request<HealthData>("/health"),
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    institution?: string;
  }) =>
    request<UserProfile>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    request<AuthTokenData>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  me: () => request<UserProfile>("/auth/me"),

  listDatasets: (params: DatasetListParams = {}) =>
    request<DatasetSummary[]>(`/datasets${datasetQuery(params)}`),
  createDataset: (payload: DatasetMetadataInput) =>
    request<DatasetSummary>("/datasets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDataset: (datasetId: string) => request<DatasetSummary>(`/datasets/${datasetId}`),
  updateDataset: (datasetId: string, payload: DatasetMetadataInput) =>
    request<DatasetSummary>(`/datasets/${datasetId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  archiveDataset: (datasetId: string) =>
    request<DatasetSummary>(`/datasets/${datasetId}/archive`, { method: "POST" }),
  unarchiveDataset: (datasetId: string) =>
    request<DatasetSummary>(`/datasets/${datasetId}/unarchive`, { method: "POST" }),

  listVersions: (datasetId: string) =>
    request<DatasetVersion[]>(`/datasets/${datasetId}/versions`),
  getVersion: (datasetId: string, versionId: string) =>
    request<DatasetVersion>(`/datasets/${datasetId}/versions/${versionId}`),
  listColumns: (datasetId: string, versionId?: string) => {
    const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : "";
    return request<ColumnProfile[]>(`/datasets/${datasetId}/columns${query}`);
  },
  updateColumnRole: (
    datasetId: string,
    columnId: string,
    payload: { semantic_role: SemanticRole | null; unit: string | null }
  ) =>
    request<ColumnProfile>(`/datasets/${datasetId}/columns/${columnId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listPermissions: (datasetId: string) =>
    request<DatasetPermission[]>(`/datasets/${datasetId}/permissions`),
  grantPermission: (
    datasetId: string,
    payload: { user_email: string; permission: PermissionValue }
  ) =>
    request<DatasetPermission>(`/datasets/${datasetId}/permissions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePermission: (datasetId: string, userId: string, permission: PermissionValue) =>
    request<DatasetPermission>(`/datasets/${datasetId}/permissions/${userId}`, {
      method: "PATCH",
      body: JSON.stringify({ permission }),
    }),
  revokePermission: (datasetId: string, userId: string) =>
    request<{ status: string }>(`/datasets/${datasetId}/permissions/${userId}`, {
      method: "DELETE",
    }),

  inspectUpload: (file: File, sheetName?: string, headerRow = 0) => {
    const form = new FormData();
    form.append("file", file);
    if (sheetName) form.append("sheet_name", sheetName);
    form.append("header_row", String(headerRow));
    return request<UploadInspection>("/datasets/uploads/inspect", {
      method: "POST",
      body: form,
    });
  },
  uploadDataset: (
    file: File,
    metadata: DatasetMetadataInput,
    sheetName?: string,
    headerRow = 0
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("metadata_json", JSON.stringify(metadata));
    if (sheetName) form.append("sheet_name", sheetName);
    form.append("header_row", String(headerRow));
    return request<UploadAccepted>("/datasets/uploads", { method: "POST", body: form });
  },
  uploadVersion: (datasetId: string, file: File, sheetName?: string, headerRow = 0) => {
    const form = new FormData();
    form.append("file", file);
    if (sheetName) form.append("sheet_name", sheetName);
    form.append("header_row", String(headerRow));
    return request<UploadAccepted>(`/datasets/${datasetId}/versions`, {
      method: "POST",
      body: form,
    });
  },

  previewVersion: (datasetId: string, versionId: string, offset = 0, limit = 25) =>
    request<PreviewData>(
      `/datasets/${datasetId}/versions/${versionId}/preview?offset=${offset}&limit=${limit}`
    ),
  downloadVersion: (datasetId: string, versionId: string) =>
    requestBlob(`/datasets/${datasetId}/versions/${versionId}/download`),
  job: (jobId: string) => request<JobStatusData>(`/jobs/${jobId}`),
};
