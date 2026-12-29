import React from 'react';

export function VoiceControls({
  speechRate,
  onSpeechRateChange,
  listening,
  sttSupported,
  onToggleListening,
  onStopSpeaking,
  interimText,
  textInput,
  onTextInputChange,
  onSubmitText,
  loading,
}) {
  return (
    <section aria-labelledby="voice-controls-heading" className="card voice-panel">
      <h2 id="voice-controls-heading" className="sr-only">
        Voice &amp; Accessibility Controls
      </h2>

      <details className="voice-settings">
        <summary>Voice settings</summary>
        <div className="voice-settings-content">
          <label htmlFor="speed-slider">Speech speed: {speechRate.toFixed(1)}x</label>
          <input
            id="speed-slider"
            type="range"
            min="0.6"
            max="2.0"
            step="0.1"
            value={speechRate}
            onChange={(e) => onSpeechRateChange(parseFloat(e.target.value))}
          />
          <button type="button" className="btn-secondary" onClick={onStopSpeaking}>
            Stop audio
          </button>
        </div>
      </details>

      {!sttSupported && (
        <p className="command-feedback warning-text" role="status">
          Browser Speech Recognition is unavailable in this browser. Use Chrome/Edge or type below.
        </p>
      )}

      {interimText && (
        <p className="command-feedback interim-text" aria-live="polite">
          Hearing: {interimText}
        </p>
      )}

      <form onSubmit={onSubmitText} className="text-command-form">
        <label htmlFor="command-input" className="sr-only">
          Type a voice command
        </label>
        <input
          id="command-input"
          type="text"
          value={textInput}
          onChange={(e) => onTextInputChange(e.target.value)}
          placeholder="Type a command or tap the mic..."
          disabled={loading}
        />
        <button
          type="button"
          className={`btn-primary mic-button ${listening ? 'listening' : ''}`}
          onClick={onToggleListening}
          disabled={!sttSupported || loading}
          aria-pressed={listening}
          aria-label={listening ? 'Stop listening' : 'Start voice command'}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="9" y="3" width="6" height="12" rx="3" />
            <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3m-4 0h8" />
          </svg>
          <span className="sr-only">{listening ? 'Stop listening' : 'Start voice command'} (Space)</span>
        </button>
        <button
          type="submit"
          className="btn-primary send-button"
          disabled={loading || !textInput.trim()}
          aria-label={loading ? 'Processing command' : 'Send command'}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 12h15m-7-7 7 7-7 7" />
          </svg>
          <span className="sr-only">{loading ? 'Processing...' : 'Send'}</span>
        </button>
      </form>
    </section>
  );
}
