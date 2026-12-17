export default function Header({
  user,
  workspaces,
  activeWorkspace,
  onWorkspaceChange,
  activeView,
  onViewChange,
  skippedCount,
  onOpenSkippedModal,
  onLogout,
}) {
  const isAdmin = user?.role === 'admin';

  return (
    <header className="top-header">
      <div className="header-inner">
        <div className="header-brand">
          <span className="brand-sanskrit">संस्कृत NER</span>
          <span className="brand-sub">Gold-Standard Corpus Portal</span>
        </div>

        <nav className="header-nav" aria-label="Primary Navigation">
          <button
            type="button"
            className={`nav-tab ${activeView === 'dashboard' ? 'active' : ''}`}
            onClick={() => onViewChange('dashboard')}
          >
            Dashboard
          </button>
          <button
            type="button"
            className={`nav-tab ${activeView === 'annotate' ? 'active' : ''}`}
            onClick={() => onViewChange('annotate')}
          >
            Annotate
          </button>
        </nav>

        <div className="header-controls">
          <div className="workspace-select-wrap">
            <label htmlFor="workspace-switcher" className="sr-only">
              Workspace
            </label>
            <select
              id="workspace-switcher"
              className="workspace-select"
              value={activeWorkspace}
              onChange={(e) => onWorkspaceChange(e.target.value)}
              disabled={!isAdmin}
              title={
                isAdmin
                  ? 'Switch active workspace'
                  : 'Annotator workspace is strictly isolated to your assigned range'
              }
            >
              {isAdmin && <option value="all">All Workspaces (Corpus)</option>}
              {workspaces.map((ws) => {
                const locked = !isAdmin && ws.workspace !== user.username;
                return (
                  <option key={ws.workspace} value={ws.workspace} disabled={locked}>
                    {ws.display_name} ({ws.range_start}–{ws.range_end})
                    {locked ? ' 🔒' : ''}
                  </option>
                );
              })}
            </select>
          </div>

          <button
            type="button"
            className="skipped-pill"
            onClick={onOpenSkippedModal}
            title="View and resume skipped sentences in this workspace"
          >
            ⏭ Skipped Queue: <strong>{skippedCount ?? 0}</strong>
          </button>

          <div className="user-chip">
            <span className="user-name">{user?.display_name}</span>
            <span className="user-role">{user?.role}</span>
          </div>

          <button type="button" className="btn btn-outline btn-sm" onClick={onLogout}>
            Sign Out
          </button>
        </div>
      </div>
    </header>
  );
}
