import { useCallback, useEffect, useState } from "react";

import { fetchMe, logout } from "./api/client";
import Header from "./components/Header";
import Dashboard from "./pages/Dashboard";
import Login from "./pages/Login";

export default function App() {
  const [user, setUser] = useState(undefined);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    fetchMe()
      .then(setUser)
      .catch(() => setUser(null));
  }, []);

  const handleSessionExpired = useCallback(() => setUser(null), []);

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      setUser(null);
    }
  };

  if (user === undefined) {
    return (
      <main className="min-h-screen flex items-center justify-center bg-black">
        <div className="w-10 h-10 border-4 border-white/20 border-t-[#1DB954] rounded-full animate-spin" />
      </main>
    );
  }

  if (user === null) {
    return <Login />;
  }

  return (
    <div className="min-h-screen bg-black text-white">
      <Header user={user} onRefresh={() => setRefreshKey((key) => key + 1)} onLogout={handleLogout} />
      <Dashboard refreshKey={refreshKey} onSessionExpired={handleSessionExpired} />
    </div>
  );
}
