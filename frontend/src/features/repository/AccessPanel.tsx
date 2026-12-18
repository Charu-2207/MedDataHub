import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  type DatasetPermission,
  type PermissionValue,
  apiClient,
} from "../../api/client";
import {
  Badge,
  Card,
  EmptyState,
  Notice,
  PERMISSION_OPTIONS,
  buttonClass,
  describeError,
  formatDate,
  inputClass,
  secondaryButtonClass,
} from "./ui";

interface AccessPanelProps {
  datasetId: string;
  canManage: boolean;
}

export function AccessPanel({ datasetId, canManage }: AccessPanelProps) {
  const [permissions, setPermissions] = useState<DatasetPermission[]>([]);
  const [email, setEmail] = useState("");
  const [permission, setPermission] = useState<PermissionValue>("viewer");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(() => {
    let active = true;
    setLoading(true);
    setError(null);
    apiClient
      .listPermissions(datasetId)
      .then((data) => {
        if (active) setPermissions(data);
      })
      .catch((err) => {
        if (active) setError(describeError(err, "Permissions could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId]);

  useEffect(() => reload(), [reload]);

  async function handleGrant(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await apiClient.grantPermission(datasetId, { user_email: email.trim(), permission });
      setEmail("");
      reload();
    } catch (err) {
      setError(describeError(err, "Permission grant failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleUpdate(targetUserId: string, value: PermissionValue) {
    setBusy(true);
    setError(null);
    try {
      await apiClient.updatePermission(datasetId, targetUserId, value);
      reload();
    } catch (err) {
      setError(describeError(err, "Permission update failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(targetUserId: string) {
    setBusy(true);
    setError(null);
    try {
      await apiClient.revokePermission(datasetId, targetUserId);
      reload();
    } catch (err) {
      setError(describeError(err, "Permission revocation failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Researcher access"
      description="Sharing is explicit. Revocation removes only the access grant, never dataset rows or versions."
    >
      {!canManage && (
        <div className="mb-4">
          <Notice>Access grants and sharing controls are managed by the dataset owner or an administrator.</Notice>
        </div>
      )}
      {error && (
        <div className="mb-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}

      {canManage && (
        <form onSubmit={handleGrant} className="mb-5 grid gap-3 md:grid-cols-3">
          <div className="md:col-span-2">
            <label className="block text-sm font-medium text-slate-700">Researcher email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={inputClass}
              placeholder="collaborator@institution.edu"
            />
          </div>
          <div className="flex items-end gap-2">
            <div className="w-full">
              <label className="block text-sm font-medium text-slate-700">Access</label>
              <select
                value={permission}
                onChange={(event) => setPermission(event.target.value as PermissionValue)}
                className={inputClass}
              >
                {PERMISSION_OPTIONS.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </div>
            <button type="submit" disabled={busy} className={buttonClass}>
              Grant
            </button>
          </div>
        </form>
      )}

      {loading && <p className="text-sm text-slate-500">Loading access list...</p>}

      {!loading && canManage && permissions.length === 0 && (
        <EmptyState
          title="No collaborators yet"
          description="Grant viewer or editor access to a registered researcher account."
        />
      )}

      <div className="space-y-2">
        {permissions.map((entry) => (
          <div
            key={entry.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 px-4 py-3"
          >
            <div>
              <p className="text-sm font-medium text-slate-900">{entry.user_email ?? "Unknown account"}</p>
              <p className="text-xs text-slate-500">
                Granted {formatDate(entry.granted_at)} · {entry.permission}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge>{entry.permission}</Badge>
              {canManage && (
                <>
                  <select
                    value={entry.permission === "viewer" || entry.permission === "editor" ? entry.permission : "viewer"}
                    onChange={(event) => handleUpdate(entry.user_id, event.target.value as PermissionValue)}
                    disabled={busy}
                    className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                  >
                    {PERMISSION_OPTIONS.map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() => handleRevoke(entry.user_id)}
                    disabled={busy}
                    className={secondaryButtonClass}
                  >
                    Revoke
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
