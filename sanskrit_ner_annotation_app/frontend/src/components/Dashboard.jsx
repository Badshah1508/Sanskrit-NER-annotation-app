export default function Dashboard({
  user,
  stats,
  workspaces,
  activeWorkspace,
  onSelectWorkspace,
  onStartAnnotating,
  onExport,
  exporting,
  loading,
}) {
  const isAdmin = user?.role === 'admin';
  const pct = stats ? stats.completion_percentage : 0;

  return (
    <section className="dashboard-container">
      <div className="dashboard-hero">
        <div>
          <h2 className="section-title">
            Workspace Overview:{' '}
            <span className="accent-text">
              {activeWorkspace === 'all' ? 'All Workspaces' : activeWorkspace.toUpperCase()}
            </span>
          </h2>
          {stats && (
            <p className="range-subtitle">
              Sentence Position Range: <strong>#{stats.range_start}</strong> –{' '}
              <strong>#{stats.range_end}</strong> &bull; Total Documents:{' '}
              <strong>{stats.total_documents}</strong>
            </p>
          )}
        </div>

        <div className="hero-actions">
          <button type="button" className="btn btn-primary" onClick={onStartAnnotating}>
            ▶ Open Annotation Queue
          </button>

          {isAdmin && (
            <>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => onExport('csv')}
                disabled={exporting}
              >
                {exporting ? 'Exporting...' : '⬇ Export Verified CSV'}
              </button>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => onExport('conll')}
                disabled={exporting}
              >
                ⬇ Export CoNLL
              </button>
            </>
          )}
        </div>
      </div>

      <div className="progress-card">
        <div className="progress-header">
          <span>Verification Progress</span>
          <strong>
            {stats ? `${stats.verified_sentences} / ${stats.assigned_sentences}` : '—'} ({pct}%)
          </strong>
        </div>
        <div className="progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div className="progress-fill" style={{ width: `${Math.min(100, pct)}%` }} />
        </div>
      </div>

      {loading && !stats ? (
        <div className="loading-box">Loading workspace statistics...</div>
      ) : (
        <div className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Total Sentences</span>
            <strong className="stat-value">{stats?.total_sentences ?? 0}</strong>
          </div>
          <div className="stat-card">
            <span className="stat-label">Total Tokens</span>
            <strong className="stat-value">{stats?.total_tokens ?? 0}</strong>
          </div>
          <div className="stat-card stat-pending">
            <span className="stat-label">Pending</span>
            <strong className="stat-value">{stats?.pending_sentences ?? 0}</strong>
          </div>
          <div className="stat-card stat-progress">
            <span className="stat-label">In Progress</span>
            <strong className="stat-value">{stats?.in_progress_sentences ?? 0}</strong>
          </div>
          <div className="stat-card stat-skipped">
            <span className="stat-label">Skipped Sentences</span>
            <strong className="stat-value">{stats?.skipped_sentences ?? 0}</strong>
          </div>
          <div className="stat-card stat-verified">
            <span className="stat-label">Verified Sentences</span>
            <strong className="stat-value">{stats?.verified_sentences ?? 0}</strong>
          </div>
        </div>
      )}

      <div className="workspaces-section">
        <div className="workspaces-header">
          <h3>7 Expert Workspaces (Position-Based Isolation)</h3>
          {isAdmin && (
            <button
              type="button"
              className={`btn btn-sm ${activeWorkspace === 'all' ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => onSelectWorkspace('all')}
            >
              All Workspaces
            </button>
          )}
        </div>

        <div className="workspace-grid">
          {workspaces.map((ws) => {
            const isSelected = activeWorkspace === ws.workspace;
            const canSelect = isAdmin || ws.workspace === user.username;
            const wsPct =
              ws.sentence_count > 0
                ? Math.round((ws.verified_sentences / ws.sentence_count) * 100)
                : 0;

            return (
              <button
                key={ws.workspace}
                type="button"
                disabled={!canSelect}
                onClick={() => canSelect && onSelectWorkspace(ws.workspace)}
                className={`workspace-card ${isSelected ? 'selected' : ''} ${
                  !canSelect ? 'locked' : ''
                }`}
              >
                <div className="ws-card-top">
                  <strong>{ws.display_name}</strong>
                  <span className="ws-badge">{ws.workspace}</span>
                </div>
                <div className="ws-range">
                  Positions #{ws.range_start} – #{ws.range_end}
                </div>
                <div className="ws-metrics">
                  <span>{ws.sentence_count} sentences</span>
                  <span>{ws.document_count} docs</span>
                </div>
                <div className="ws-metrics">
                  <span className="ws-verified-txt">{ws.verified_sentences} verified ({wsPct}%)</span>
                  <span className="ws-skipped-txt">{ws.skipped_sentences} skipped</span>
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
