import { useEffect, useMemo, useState } from 'react';
import { NER_TAGS, NER_TAG_MAP, getTagStyle } from '../config/nerTags';

export default function AnnotationWorkspace({
  sentence,
  stats,
  activeRange,
  loading,
  saving,
  error,
  statusNotice,
  onSaveDraft,
  onSkipSentence,
  onVerifySentence,
  onReloadQueue,
}) {
  const [tokenTags, setTokenTags] = useState({});
  const [note, setNote] = useState('');
  const [validationError, setValidationError] = useState(null);

  useEffect(() => {
    if (!sentence) {
      setTokenTags({});
      setNote('');
      setValidationError(null);
      return;
    }
    const initial = {};
    for (const tok of sentence.tokens) {
      initial[tok.token_id] = tok.gold_ner_tag || '';
    }
    setTokenTags(initial);
    setNote(sentence.annotation_note || '');
    setValidationError(null);
  }, [sentence]);

  // Frontend safeguard: verify sentence_position belongs to active workspace range
  const rangeViolation = useMemo(() => {
    if (!sentence || !activeRange) return false;
    return (
      sentence.sentence_position < activeRange.start ||
      sentence.sentence_position > activeRange.end
    );
  }, [sentence, activeRange]);

  const unassignedCount = useMemo(() => {
    if (!sentence) return 0;
    return sentence.tokens.filter((t) => !tokenTags[t.token_id]).length;
  }, [sentence, tokenTags]);

  // Strict completion check: NEVER show Congratulations on errors or empty/incomplete state
  const isStrictlyCompleted = Boolean(
    !error &&
      !loading &&
      !sentence &&
      stats &&
      stats.is_completed === true &&
      stats.assigned_sentences > 0 &&
      stats.verified_sentences === stats.assigned_sentences &&
      stats.pending_sentences === 0 &&
      stats.in_progress_sentences === 0 &&
      stats.skipped_sentences === 0
  );

  const buildPayload = () => ({
    tokens: sentence.tokens.map((t) => ({
      token_id: t.token_id,
      gold_ner_tag: tokenTags[t.token_id] || null,
    })),
    annotation_note: note,
  });

  const handleTagChange = (tokenId, value) => {
    setValidationError(null);
    setTokenTags((prev) => ({
      ...prev,
      [tokenId]: value,
    }));
  };

  const handleFillUnassignedAsO = () => {
    if (!sentence) return;
    setValidationError(null);
    setTokenTags((prev) => {
      const next = { ...prev };
      for (const tok of sentence.tokens) {
        if (!next[tok.token_id]) {
          next[tok.token_id] = 'O';
        }
      }
      return next;
    });
  };

  const handleVerifyClick = () => {
    if (!sentence) return;
    if (unassignedCount > 0) {
      setValidationError(
        `${unassignedCount} token(s) still have "-- Select Tag --". Tag every token (or click "Fill Unassigned as O" and review) before Save & Next.`
      );
      return;
    }
    setValidationError(null);
    onVerifySentence(sentence.annotation_id, buildPayload());
  };

  if (loading && !sentence) {
    return <div className="loading-box">Loading next Sanskrit sentence...</div>;
  }

  if (isStrictlyCompleted) {
    return (
      <div className="completion-card">
        <div className="completion-icon">🎉</div>
        <h2>Congratulations! Workspace 100% Verified</h2>
        <p>
          All <strong>{stats.verified_sentences}</strong> assigned sentences (
          <strong>{stats.total_tokens}</strong> tokens) in range{' '}
          <strong>#{stats.range_start}–#{stats.range_end}</strong> have been verified with zero
          pending, in-progress, or skipped sentences remaining.
        </p>
      </div>
    );
  }

  if (rangeViolation) {
    return (
      <div className="error-banner" role="alert">
        Security safeguard triggered: Sentence position #{sentence.sentence_position} is outside the
        authorized workspace range [{activeRange.start}–{activeRange.end}].
      </div>
    );
  }

  if (!sentence) {
    return (
      <div className="empty-state">
        {error ? (
          <div className="error-banner" role="alert">
            {error}
          </div>
        ) : (
          <p>No sentence loaded.</p>
        )}
        <button type="button" className="btn btn-primary" onClick={onReloadQueue}>
          Retry Queue Fetch
        </button>
      </div>
    );
  }

  return (
    <section className="annotation-container">
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}
      {statusNotice && <div className="success-banner">{statusNotice}</div>}
      {validationError && (
        <div className="warning-banner" role="alert">
          {validationError}
        </div>
      )}

      {/* Sentence Display Card */}
      <div className="sentence-card">
        <div className="sentence-meta-row">
          <div className="meta-badges">
            <span className="meta-pill meta-pos">Global Position #{sentence.sentence_position}</span>
            <span className="meta-pill">Doc ID: {sentence.doc_id}</span>
            <span className="meta-pill">Annotation ID: {sentence.annotation_id}</span>
            <span className={`status-pill status-${sentence.annotation_status}`}>
              {sentence.annotation_status.replace('_', ' ')}
            </span>
          </div>

          <div className={`unassigned-counter ${unassignedCount === 0 ? 'all-tagged' : ''}`}>
            Unassigned: <strong>{unassignedCount}</strong> / {sentence.tokens.length}
          </div>
        </div>

        <p className="devanagari-sentence main-sentence" lang="sa">
          {sentence.sentence_text}
        </p>

        {/* Inline highlighted preview of currently assigned tokens */}
        <div className="inline-token-preview" lang="sa">
          {sentence.tokens.map((tok) => {
            const tag = tokenTags[tok.token_id];
            const style = tag ? getTagStyle(tag) : undefined;
            return (
              <span
                key={tok.token_id}
                className={`preview-chip ${tag ? 'tagged' : 'unassigned'}`}
                style={style}
                title={tag ? `${tok.token} → ${tag}` : `${tok.token} (unassigned)`}
              >
                <span className="preview-word">{tok.token}</span>
                {tag && <span className="preview-tag">{tag}</span>}
              </span>
            );
          })}
        </div>
      </div>

      {/* Approved 10-Tag Legend */}
      <div className="tag-legend" aria-label="Approved Sanskrit NER Tag Legend">
        {NER_TAGS.map((t) => (
          <span
            key={t.tag}
            className="legend-badge"
            style={{ color: t.color, backgroundColor: t.bg, borderColor: t.border }}
            title={`${t.name}: ${t.description}`}
          >
            <strong>{t.tag}</strong>
            <span className="legend-name">{t.name}</span>
          </span>
        ))}
      </div>

      {/* Toolbar */}
      <div className="action-toolbar">
        <button
          type="button"
          className="btn btn-accent"
          onClick={handleFillUnassignedAsO}
          disabled={saving || unassignedCount === 0}
          title="Mark all remaining unassigned tokens as O (Non-entity) for review"
        >
          ⚡ Fill Unassigned as O
        </button>

        <div className="toolbar-right">
          <button
            type="button"
            className="btn btn-outline"
            onClick={() => onSaveDraft(sentence.annotation_id, buildPayload())}
            disabled={saving}
          >
            💾 Save Draft
          </button>
          <button
            type="button"
            className="btn btn-warning"
            onClick={() => onSkipSentence(sentence.annotation_id, buildPayload())}
            disabled={saving}
          >
            ⏭ Skip Sentence
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleVerifyClick}
            disabled={saving}
          >
            {saving ? 'Saving...' : '✓ Save & Next'}
          </button>
        </div>
      </div>

      {/* Desktop Token Table */}
      <div className="token-table-wrap desktop-only">
        <table className="token-table">
          <thead>
            <tr>
              <th style={{ width: '68px' }}>#</th>
              <th>Token (पदम्)</th>
              <th style={{ width: '160px' }}>RegEx Hint</th>
              <th style={{ width: '280px' }}>Expert NER Tag</th>
              <th style={{ width: '140px' }}>Tag Badge</th>
            </tr>
          </thead>
          <tbody>
            {sentence.tokens.map((tok) => {
              const selectedTag = tokenTags[tok.token_id] || '';
              const tagMeta = selectedTag ? NER_TAG_MAP[selectedTag] : null;
              const hintMeta = tok.ner_hint ? NER_TAG_MAP[tok.ner_hint] : null;

              return (
                <tr key={tok.token_id} className={!selectedTag ? 'row-unassigned' : ''}>
                  <td className="col-num">{tok.token_id}</td>
                  <td className="col-token devanagari-token" lang="sa">
                    {tok.token}
                  </td>
                  <td>
                    {hintMeta ? (
                      <span
                        className="hint-badge"
                        style={{
                          color: hintMeta.color,
                          backgroundColor: hintMeta.bg,
                          borderColor: hintMeta.border,
                        }}
                        title="Optional read-only RegEx hint"
                      >
                        Hint: {tok.ner_hint}
                      </span>
                    ) : (
                      <span className="hint-none">—</span>
                    )}
                  </td>
                  <td>
                    <select
                      aria-label={`NER tag for token ${tok.token_id} ${tok.token}`}
                      className={`tag-select ${!selectedTag ? 'unselected' : ''}`}
                      value={selectedTag}
                      onChange={(e) => handleTagChange(tok.token_id, e.target.value)}
                      disabled={saving}
                    >
                      <option value="">-- Select Tag --</option>
                      {NER_TAGS.map((t) => (
                        <option key={t.tag} value={t.tag}>
                          {t.tag} — {t.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    {tagMeta ? (
                      <span
                        className="tag-badge"
                        style={{
                          color: tagMeta.color,
                          backgroundColor: tagMeta.bg,
                          borderColor: tagMeta.border,
                        }}
                      >
                        {tagMeta.tag}
                      </span>
                    ) : (
                      <span className="tag-badge tag-empty">Unassigned</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Mobile Responsive Card View */}
      <div className="token-cards-mobile mobile-only">
        {sentence.tokens.map((tok) => {
          const selectedTag = tokenTags[tok.token_id] || '';
          const tagMeta = selectedTag ? NER_TAG_MAP[selectedTag] : null;
          const hintMeta = tok.ner_hint ? NER_TAG_MAP[tok.ner_hint] : null;

          return (
            <div key={tok.token_id} className={`mobile-token-card ${!selectedTag ? 'unassigned' : ''}`}>
              <div className="mobile-card-top">
                <span className="col-num">#{tok.token_id}</span>
                <span className="devanagari-token mobile-word" lang="sa">
                  {tok.token}
                </span>
                {tagMeta ? (
                  <span
                    className="tag-badge"
                    style={{
                      color: tagMeta.color,
                      backgroundColor: tagMeta.bg,
                      borderColor: tagMeta.border,
                    }}
                  >
                    {tagMeta.tag}
                  </span>
                ) : (
                  <span className="tag-badge tag-empty">Unassigned</span>
                )}
              </div>

              {hintMeta && (
                <div className="mobile-hint-row">
                  <span
                    className="hint-badge"
                    style={{
                      color: hintMeta.color,
                      backgroundColor: hintMeta.bg,
                      borderColor: hintMeta.border,
                    }}
                  >
                    Hint: {tok.ner_hint}
                  </span>
                </div>
              )}

              <select
                aria-label={`Mobile NER tag for token ${tok.token_id} ${tok.token}`}
                className={`tag-select ${!selectedTag ? 'unselected' : ''}`}
                value={selectedTag}
                onChange={(e) => handleTagChange(tok.token_id, e.target.value)}
                disabled={saving}
              >
                <option value="">-- Select Tag --</option>
                {NER_TAGS.map((t) => (
                  <option key={t.tag} value={t.tag}>
                    {t.tag} — {t.name}
                  </option>
                ))}
              </select>
            </div>
          );
        })}
      </div>

      {/* Note & Bottom Action Bar */}
      <div className="note-box">
        <label htmlFor="annotation-note">Annotation Note (Optional)</label>
        <textarea
          id="annotation-note"
          rows={2}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Add ambiguity notes, sandhi remarks, or entity boundary questions..."
          disabled={saving}
        />
      </div>
    </section>
  );
}
