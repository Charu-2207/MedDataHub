import { useEffect, useState } from "react";
import { HealthData, UserProfile, apiClient } from "../api/client";
import { ClinicalDisclaimerBanner } from "./ClinicalDisclaimerBanner";
import { RepositoryPage } from "../features/repository/RepositoryPage";

export type ModuleKey =
  | "repository"
  | "etl"
  | "quality"
  | "population"
  | "ai_readiness"
  | "synthmed";

const MODULES: { key: ModuleKey; title: string; phase: string; summary: string }[] = [
  {
    key: "repository",
    title: "1. Dataset Repository",
    phase: "Phase 1",
    summary: "Immutable CSV/Excel uploads, SHA-256 verification, dynamic schema profiling, and ACLs.",
  },
  {
    key: "etl",
    title: "2. ETL & Harmonisation",
    phase: "Phase 3",
    summary: "Traceable, non-destructive transformations producing derived dataset versions.",
  },
  {
    key: "quality",
    title: "3. 4D Data Quality",
    phase: "Phase 2",
    summary: "Independent Completeness, Uniqueness, Validity, and Consistency assessments.",
  },
  {
    key: "population",
    title: "4. Population Representation",
    phase: "Phase 2",
    summary: "Demographic marginal and intersectional subgroup distribution evaluation.",
  },
  {
    key: "ai_readiness",
    title: "5. Task-Specific AI Readiness",
    phase: "Phase 4",
    summary: "Readiness checks for binary classification, multiclass classification, and regression.",
  },
  {
    key: "synthmed",
    title: "6. SynthMed (Optional)",
    phase: "Phase 5",
    summary: "Configurable synthetic generation with independent Fidelity, Privacy, and Utility scores.",
  },
];

interface AppShellProps {
  user: UserProfile;
  onLogout: () => void;
}

export function AppShell({ user, onLogout }: AppShellProps) {
  const [activeModule, setActiveModule] = useState<ModuleKey>("repository");
  const [health, setHealth] = useState<HealthData | null>(null);

  useEffect(() => {
    apiClient.health().then(setHealth).catch(() => setHealth({ status: "unreachable", database: "unknown" }));
  }, []);

  const current = MODULES.find((m) => m.key === activeModule) ?? MODULES[0];

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="flex w-72 flex-col border-r border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-5 py-4">
          <h1 className="text-lg font-bold text-slate-900">MedDataHub</h1>
          <p className="text-xs text-slate-500">Modular Research Platform</p>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {MODULES.map((mod) => (
            <button
              key={mod.key}
              type="button"
              onClick={() => setActiveModule(mod.key)}
              className={`w-full rounded-lg px-3 py-2.5 text-left text-sm transition ${
                activeModule === mod.key
                  ? "bg-teal-50 font-semibold text-teal-800"
                  : "text-slate-700 hover:bg-slate-100"
              }`}
            >
              <div>{mod.title}</div>
              <div className="text-xs font-normal text-slate-500">{mod.phase}</div>
            </button>
          ))}
        </nav>

        <div className="border-t border-slate-200 p-4 text-xs text-slate-600">
          <div className="font-medium text-slate-900">{user.full_name}</div>
          <div className="truncate">{user.email}</div>
          <button
            type="button"
            onClick={onLogout}
            className="mt-3 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            Sign Out
          </button>
        </div>
      </aside>

      <main className="flex-1 p-8">
        <div className="mx-auto max-w-7xl space-y-6">
          <ClinicalDisclaimerBanner />

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div>
              <span className="inline-block rounded-full bg-teal-100 px-2.5 py-0.5 text-xs font-semibold text-teal-800">
                {current.phase}
              </span>
              <h2 className="mt-2 text-xl font-bold text-slate-900">{current.title}</h2>
              <p className="mt-1 text-sm text-slate-600">{current.summary}</p>
            </div>
            {health && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                API: <span className="font-semibold">{health.status}</span> · DB:{" "}
                <span className="font-semibold">{health.database}</span>
              </div>
            )}
          </div>

          {activeModule === "repository" ? (
            <RepositoryPage user={user} />
          ) : (
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <p className="text-sm text-slate-600">
                {current.title} is planned for a later phase. Module 1 is now available in the Dataset
                Repository workspace.
              </p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
