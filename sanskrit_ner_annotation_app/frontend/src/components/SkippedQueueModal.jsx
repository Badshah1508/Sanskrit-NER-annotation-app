export default function SkippedQueueModal({
  isOpen,
  onClose,
  skippedItems,
  loading,
  error,
  onResume,
  resumingId,
}) {
  if (!isOpen) return null;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="skipped-modal-title">
      <div className="modal-panel">
        <div className="modal-header">
          <div>
            <h3 id="skipped-modal-title">⏭ Skipped Sentences Queue</h3>
            <p className="modal-subtitle">
              Resume any skipped sentence in your active workspace to complete its NER tags.
            </p>
          </div>
          <button type="button" className="btn btn-outline btn-sm" onClick={onClose}>
            ✕ Close
          </button>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <div className="modal-body">
          {loading ? (
            <div className="loading-box">Loading skipped queue...</div>
          ) : skippedItems.length === 0 ? (
            <div className="empty-state">
              No skipped sentences in this workspace.
            </div>
          ) : (
            <div className="skipped-list">
              {skippedItems.map((item) => (
                <div key={item.annotation_id} className="skipped-item">
                  <div className="skipped-item-meta">
                    <span className="meta-pill">Pos #{item.sentence_position}</span>
                    <span className="meta-pill">Doc {item.doc_id}</span>
                    <span className="meta-pill">ID {item.annotation_id}</span>
                    <span className="meta-pill">
                      {item.assigned_tag_count} / {item.token_count} tagged
                    </span>
                  </div>
                  <p className="devanagari-sentence skipped-text">{item.sentence_text}</p>
                  {item.annotation_note && (
                    <p className="skipped-note">Note: {item.annotation_note}</p>
                  )}
                  <div className="skipped-actions">
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={resumingId === item.annotation_id}
                      onClick={() => onResume(item.annotation_id)}
                    >
                      {resumingId === item.annotation_id ? 'Resuming...' : '▶ Resume'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
