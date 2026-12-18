import { useEffect, useState } from "react";
import { UserProfile, apiClient, getStoredToken, setStoredToken } from "./api/client";
import { AppShell } from "./components/AppShell";
import { AuthPage } from "./features/auth/AuthPage";

export function App() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [checking, setChecking] = useState(Boolean(getStoredToken()));

  useEffect(() => {
    if (!getStoredToken()) return;
    apiClient
      .me()
      .then(setUser)
      .catch(() => setStoredToken(null))
      .finally(() => setChecking(false));
  }, []);

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-600">
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return <AuthPage onAuthenticated={setUser} />;
  }

  return (
    <AppShell
      user={user}
      onLogout={() => {
        setStoredToken(null);
        setUser(null);
      }}
    />
  );
}

export default App;
