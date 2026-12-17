import { useCallback, useEffect, useMemo, useState } from 'react';
import { apiFetch, downloadExportFile, withWorkspace } from './api/client';
import AnnotationWorkspace from './components/AnnotationWorkspace';
import Dashboard from './components/Dashboard';
import Header from './components/Header';
import LoginPage from './components/LoginPage';
import SkippedQueueModal from './components/SkippedQueueModal';

const TOKEN_STORAGE_KEY = 'sanskrit_ner_token';

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_STORAGE_KEY) || '');
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(Boolean(localStorage.getItem(TOKEN_STORAGE_KEY)));
  const [loginError, setLoginError] = useState(null);

  const [activeView, setActiveView] = useState('dashboard');
  const [workspaces, setWorkspaces] = useState([]);
  const [activeWorkspace, setActiveWorkspace] = useState('');

  const [stats, setStats] = useState(null);
  const [sentence, setSentence] = useState(null);
  const [loadingData, setLoadingData] = useState(false);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState(null);
  const [statusNotice, setStatusNotice] = useState(null);

  const [skippedModalOpen, setSkippedModalOpen] = useState(false);
  const [skippedItems, setSkippedItems] = useState([]);
  const [skippedLoading, setSkippedLoading] = useState(false);
  const [skippedError, setSkippedError] = useState(null);
  const [resumingId, setResumingId] = useState(null);

  const handleLogout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken('');
    setUser(null);
    setWorkspaces([]);
    setActiveWorkspace('');
    setStats(null);
    setSentence(null);
    setError(null);
    setStatusNotice(null);
    setSkippedModalOpen(false);
    setSkippedItems([]);
  }, []);

  const loadWorkspaceData = useCallback(
    async (authToken, wsName, { fetchSentence = true } = {}) => {
      if (!authToken || !wsName) return;
      setLoadingData(true);
      setError(null);

      try {
        const [wsList, statsData] = await Promise.all([
          apiFetch('/api/dataset/workspaces', { token: authToken }),
          apiFetch(withWorkspace('/api/dataset/stats', wsName), { token: authToken }),
        ]);
        setWorkspaces(wsList);
        setStats(statsData);

        if (fetchSentence) {
          try {
            const nextSent = await apiFetch(
              withWorkspace('/api/dataset/sentences/next', wsName),
              { token: authToken }
            );
            setSentence(nextSent);
          } catch (err) {
            setSentence(null);
            if (err.status === 404 && String(err.message).startsWith('COMPLETED:')) {
              // Completion will be rendered ONLY if statsData.is_completed is strictly true
              if (!statsData.is_completed) {
                setError('Queue returned completed, but workspace counts are not 100% verified.');
              }
            } else {
              setError(err.message || 'Failed to fetch next sentence.');
            }
          }
        }
      } catch (err) {
        if (err.status === 401) {
          handleLogout();
          return;
        }
        setSentence(null);
        setError(err.message || 'Failed to load workspace data.');
      } finally {
        setLoadingData(false);
      }
    },
    [handleLogout]
  );

  // Restore existing JWT session on startup
  useEffect(() => {
    if (!token) {
      setAuthLoading(false);
      return;
    }

    let cancelled = false;
    (async () => {
      setAuthLoading(true);
      try {
        const me = await apiFetch('/api/auth/me', { token });
        if (cancelled) return;
        setUser(me);
        const defaultWs = me.role === 'admin' ? 'all' : me.username;
        setActiveWorkspace(defaultWs);
        await loadWorkspaceData(token, defaultWs, { fetchSentence: true });
      } catch {
        if (!cancelled) {
          handleLogout();
        }
      } finally {
        if (!cancelled) {
          setAuthLoading(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [token, handleLogout, loadWorkspaceData]);

  const handleLogin = async (username, password) => {
    setLoginError(null);
    setAuthLoading(true);
    try {
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: { username, password },
      });
      localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
      setUser(res.user);
      setToken(res.access_token);
      const defaultWs = res.user.role === 'admin' ? 'all' : res.user.username;
      setActiveWorkspace(defaultWs);
      setActiveView('dashboard');
      await loadWorkspaceData(res.access_token, defaultWs, { fetchSentence: true });
    } catch (err) {
      setLoginError(err.message || 'Sign in failed.');
    } finally {
      setAuthLoading(false);
    }
  };

  // Workspace switching MUST immediately clear previous sentence state, completion flags, and errors
  const handleWorkspaceChange = async (nextWs) => {
    if (nextWs === activeWorkspace) return;
    setSentence(null);
    setStats(null);
    setError(null);
    setStatusNotice(null);
    setSkippedItems([]);
    setSkippedModalOpen(false);
    setActiveWorkspace(nextWs);
    await loadWorkspaceData(token, nextWs, { fetchSentence: true });
  };

  const activeRange = useMemo(() => {
    if (!user) return null;
    if (activeWorkspace === 'all') {
      return stats ? { start: stats.range_start, end: stats.range_end } : null;
    }
    const found = workspaces.find((w) => w.workspace === activeWorkspace);
    if (found) {
      return { start: found.range_start, end: found.range_end };
    }
    if (user.role !== 'admin' && user.assigned_range_start && user.assigned_range_end) {
      return { start: user.assigned_range_start, end: user.assigned_range_end };
    }
    return null;
  }, [user, activeWorkspace, workspaces, stats]);

  const refreshStatsAndWorkspaces = async () => {
    const [wsList, statsData] = await Promise.all([
      apiFetch('/api/dataset/workspaces', { token }),
      apiFetch(withWorkspace('/api/dataset/stats', activeWorkspace), { token }),
    ]);
    setWorkspaces(wsList);
    setStats(statsData);
    return statsData;
  };

  const handleSaveDraft = async (annotationId, payload) => {
    setSaving(true);
    setError(null);
    setStatusNotice(null);
    try {
      const updated = await apiFetch(
        withWorkspace(`/api/annotations/${encodeURIComponent(annotationId)}/draft`, activeWorkspace),
        { method: 'POST', body: payload, token }
      );
      setSentence(updated);
      await refreshStatsAndWorkspaces();
      setStatusNotice(`Draft saved for ${annotationId}.`);
    } catch (err) {
      setError(err.message || 'Failed to save draft.');
    } finally {
      setSaving(false);
    }
  };

  const handleSkipSentence = async (annotationId, payload) => {
    setSaving(true);
    setError(null);
    setStatusNotice(null);
    try {
      const res = await apiFetch(
        withWorkspace(`/api/annotations/${encodeURIComponent(annotationId)}/skip`, activeWorkspace),
        { method: 'POST', body: payload, token }
      );
      await refreshStatsAndWorkspaces();
      if (res.next_sentence) {
        setSentence(res.next_sentence);
        setStatusNotice(`Skipped ${annotationId}. Loaded next sentence #${res.next_sentence.sentence_position}.`);
      } else {
        setSentence(null);
        setStatusNotice(res.message || `Skipped ${annotationId}.`);
      }
    } catch (err) {
      setError(err.message || 'Failed to skip sentence.');
    } finally {
      setSaving(false);
    }
  };

  const handleVerifySentence = async (annotationId, payload) => {
    setSaving(true);
    setError(null);
    setStatusNotice(null);
    try {
      await apiFetch(
        withWorkspace(`/api/annotations/${encodeURIComponent(annotationId)}/verify`, activeWorkspace),
        { method: 'POST', body: payload, token }
      );
      const latestStats = await refreshStatsAndWorkspaces();
      try {
        const nextSent = await apiFetch(
          withWorkspace('/api/dataset/sentences/next', activeWorkspace),
          { token }
        );
        setSentence(nextSent);
        setStatusNotice(`Verified ${annotationId}! Loaded sentence #${nextSent.sentence_position}.`);
      } catch (nextErr) {
        setSentence(null);
        if (nextErr.status === 404 && String(nextErr.message).startsWith('COMPLETED:')) {
          if (!latestStats.is_completed) {
            setError('Queue completed response did not match workspace verification counts.');
          }
        } else {
          setError(nextErr.message || 'Verified sentence, but failed loading next sentence.');
        }
      }
    } catch (err) {
      setError(err.message || 'Verification failed. No changes were committed.');
    } finally {
      setSaving(false);
    }
  };

  const handleOpenSkippedModal = async () => {
    setSkippedModalOpen(true);
    setSkippedLoading(true);
    setSkippedError(null);
    try {
      const items = await apiFetch(
        withWorkspace('/api/annotations/skipped', activeWorkspace),
        { token }
      );
      setSkippedItems(items);
    } catch (err) {
      setSkippedError(err.message || 'Failed to load skipped queue.');
    } finally {
      setSkippedLoading(false);
    }
  };

  const handleResumeSkipped = async (annotationId) => {
    setResumingId(annotationId);
    setSkippedError(null);
    setError(null);
    setStatusNotice(null);
    try {
      const resumed = await apiFetch(
        withWorkspace(`/api/annotations/${encodeURIComponent(annotationId)}/resume`, activeWorkspace),
        { method: 'POST', token }
      );
      setSentence(resumed);
      await refreshStatsAndWorkspaces();
      setSkippedModalOpen(false);
      setActiveView('annotate');
      setStatusNotice(`Resumed skipped sentence ${annotationId} (Position #${resumed.sentence_position}).`);
    } catch (err) {
      setSkippedError(err.message || 'Failed to resume skipped sentence.');
    } finally {
      setResumingId(null);
    }
  };

  const handleExport = async (format) => {
    setExporting(true);
    setError(null);
    try {
      await downloadExportFile(format, activeWorkspace, token);
      setStatusNotice(`Exported verified ${format.toUpperCase()} for '${activeWorkspace}'.`);
    } catch (err) {
      setError(err.message || 'Export failed.');
    } finally {
      setExporting(false);
    }
  };

  if (authLoading && !user) {
    return (
      <div className="login-page">
        <div className="loading-box">Verifying session...</div>
      </div>
    );
  }

  if (!user) {
    return <LoginPage onLogin={handleLogin} error={loginError} loading={authLoading} />;
  }

  return (
    <div className="app-shell">
      <Header
        user={user}
        workspaces={workspaces}
        activeWorkspace={activeWorkspace}
        onWorkspaceChange={handleWorkspaceChange}
        activeView={activeView}
        onViewChange={setActiveView}
        skippedCount={stats?.skipped_sentences ?? 0}
        onOpenSkippedModal={handleOpenSkippedModal}
        onLogout={handleLogout}
      />

      <main className="main-content">
        {activeView === 'dashboard' ? (
          <>
            {error && (
              <div className="error-banner" role="alert">
                {error}
              </div>
            )}
            {statusNotice && <div className="success-banner">{statusNotice}</div>}
            <Dashboard
              user={user}
              stats={stats}
              workspaces={workspaces}
              activeWorkspace={activeWorkspace}
              onSelectWorkspace={handleWorkspaceChange}
              onStartAnnotating={() => setActiveView('annotate')}
              onExport={handleExport}
              exporting={exporting}
              loading={loadingData}
            />
          </>
        ) : (
          <AnnotationWorkspace
            sentence={sentence}
            stats={stats}
            activeRange={activeRange}
            loading={loadingData}
            saving={saving}
            error={error}
            statusNotice={statusNotice}
            onSaveDraft={handleSaveDraft}
            onSkipSentence={handleSkipSentence}
            onVerifySentence={handleVerifySentence}
            onReloadQueue={() => loadWorkspaceData(token, activeWorkspace, { fetchSentence: true })}
          />
        )}
      </main>

      <SkippedQueueModal
        isOpen={skippedModalOpen}
        onClose={() => setSkippedModalOpen(false)}
        skippedItems={skippedItems}
        loading={skippedLoading}
        error={skippedError}
        onResume={handleResumeSkipped}
        resumingId={resumingId}
      />
    </div>
  );
}
