import React, { useCallback, useEffect, useRef, useState } from 'react';
import { VoiceControls } from './components/VoiceControls';
import { useSpeechRecognition } from './hooks/useSpeechRecognition';
import { useSpeechSynthesis } from './hooks/useSpeechSynthesis';

const CONVERSATION_ID =
  typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `chat-${Date.now()}-${Math.random().toString(36).slice(2)}`;

const GREETING =
  'Welcome to VoiceCart AI. Search products naturally, select a match, and add it to your cart. Say "Proceed to checkout" to enter customer details, then confirm them, choose a simulated payment method such as Cash on Delivery, and say "Place order" when ready. No real payment or shipment occurs.';

function VoiceCartDashboard({ sessionId }) {
  const [language, setLanguage] = useState('en-IN');
  const [speechRate, setSpeechRate] = useState(1.0);
  const [textInput, setTextInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [lastAction, setLastAction] = useState('idle');
  const [checkoutState, setCheckoutState] = useState(null);
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      text: GREETING,
    },
  ]);
  const [warning, setWarning] = useState('');
  const transcriptLogRef = useRef(null);
  const [showScrollToBottom, setShowScrollToBottom] = useState(false);
  const shouldAutoScrollTranscriptRef = useRef(true);
  const isAutoScrollingTranscriptRef = useRef(false);
  const autoConversationRef = useRef(true);
  const greetingStartedRef = useRef(false);
  const requestInProgressRef = useRef(false);
  const speechInProgressRef = useRef(false);
  const startListeningRef = useRef(null);
  const stopListeningRef = useRef(null);
  const autoListenTimerRef = useRef(null);

  const { speak, stopSpeaking } = useSpeechSynthesis();

  const handleSignOut = async () => {
    setSigningOut(true);
    autoConversationRef.current = false;
    window.clearTimeout(autoListenTimerRef.current);
    stopListeningRef.current?.();
    stopSpeaking();
    try {
      const response = await fetch('/api/user/logout', { method: 'POST' });
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || 'Could not sign out.');
      }
      localStorage.removeItem('voicecart-user-session-id');
      window.location.replace('/');
    } catch (error) {
      setWarning(`Could not sign out: ${error.message}`);
      setSigningOut(false);
    }
  };

  const handleTranscriptScroll = useCallback((event) => {
    const transcriptLog = event.currentTarget;
    const isNearBottom =
      transcriptLog.scrollHeight - transcriptLog.scrollTop - transcriptLog.clientHeight <= 80;

    if (isAutoScrollingTranscriptRef.current) {
      if (isNearBottom) {
        isAutoScrollingTranscriptRef.current = false;
        shouldAutoScrollTranscriptRef.current = true;
        setShowScrollToBottom(false);
      }
      return;
    }

    shouldAutoScrollTranscriptRef.current = isNearBottom;
    setShowScrollToBottom(!isNearBottom);
  }, []);

  const stopTranscriptAutoScroll = useCallback(() => {
    isAutoScrollingTranscriptRef.current = false;
  }, []);

  const scrollTranscriptToBottom = useCallback(() => {
    const transcriptLog = transcriptLogRef.current;
    if (!transcriptLog) return;

    shouldAutoScrollTranscriptRef.current = true;
    isAutoScrollingTranscriptRef.current = true;
    setShowScrollToBottom(false);
    transcriptLog.scrollTo({ top: transcriptLog.scrollHeight, behavior: 'smooth' });
  }, []);

  const scheduleAutomaticListening = useCallback(() => {
    window.clearTimeout(autoListenTimerRef.current);
    if (!autoConversationRef.current) return;
    autoListenTimerRef.current = window.setTimeout(() => {
      if (
        autoConversationRef.current &&
        !requestInProgressRef.current &&
        !speechInProgressRef.current
      ) {
        startListeningRef.current?.();
      }
    }, 250);
  }, []);

  const speakAndResume = useCallback(
    (text, options = {}) => {
      if (typeof window === 'undefined' || !window.speechSynthesis || !text) {
        speechInProgressRef.current = false;
        scheduleAutomaticListening();
        return;
      }

      speechInProgressRef.current = true;
      const { onEnd, onError, ...speechOptions } = options;
      speak(text, {
        ...speechOptions,
        onEnd: () => {
          speechInProgressRef.current = false;
          onEnd?.();
          scheduleAutomaticListening();
        },
        onError: (event) => {
          speechInProgressRef.current = false;
          onError?.(event);
          scheduleAutomaticListening();
        },
      });
    },
    [scheduleAutomaticListening, speak]
  );

  useEffect(() => {
    const transcriptLog = transcriptLogRef.current;
    if (transcriptLog) {
      shouldAutoScrollTranscriptRef.current = true;
      isAutoScrollingTranscriptRef.current = true;
      transcriptLog.scrollTo({ top: transcriptLog.scrollHeight, behavior: 'smooth' });
    }
  }, [messages]);

  const announce = useCallback(
    (text) => {
      setMessages((prev) => [...prev, { role: 'assistant', text }]);
      speakAndResume(text, { language, rate: speechRate });
    },
    [language, speakAndResume, speechRate]
  );

  useEffect(() => {
    fetch('/api/preferences')
      .then((r) => (r.ok ? r.json() : null))
      .then((prefs) => {
        if (prefs) {
          setLanguage(prefs.language || 'en-IN');
          setSpeechRate(prefs.speech_rate || 1.0);
        }
      })
      .catch(() => {});
  }, []);

  const syncPreferences = useCallback((patch) => {
    fetch('/api/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }).catch(() => {});
  }, []);

  const sendCommand = useCallback(
    async (text) => {
      const cleaned = text.trim();
      if (!cleaned) return;
      if (/^(stop listening|pause voice conversation|end (?:the )?conversation|exit(?: the)? conversation|goodbye)$/i.test(cleaned)) {
        autoConversationRef.current = false;
        window.clearTimeout(autoListenTimerRef.current);
        stopListening();
        setMessages((prev) => [...prev, { role: 'user', text: cleaned }]);
        setWarning('Voice conversation paused. Use the microphone button to continue.');
        return;
      }
      requestInProgressRef.current = true;
      setLoading(true);
      setWarning('');
      setMessages((prev) => [...prev, { role: 'user', text: cleaned }]);

      try {
        const res = await fetch('/api/voice/turn', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: sessionId,
            conversation_id: CONVERSATION_ID,
            text: cleaned,
            language,
          }),
        });
        if (!res.ok) {
          throw new Error(`Server returned HTTP ${res.status}`);
        }
        const data = await res.json();
        if (data.checkout_state) {
          setCheckoutState(data.checkout_state);
          if (data.checkout_state.stage === 'order_placed') {
            autoConversationRef.current = false;
            window.clearTimeout(autoListenTimerRef.current);
          }
        }
        if (data.browser_action) {
          setLastAction(data.browser_action);
        }
        if (data.warning) {
          setWarning(data.warning);
        }
        setMessages((prev) => [...prev, { role: 'assistant', text: data.display_response }]);
        speakAndResume(data.spoken_response, { language: data.language, rate: speechRate });
      } catch (err) {
        const errMsg = `Error communicating with VoiceCart backend: ${err.message}`;
        setWarning(errMsg);
        announce(errMsg);
      } finally {
        requestInProgressRef.current = false;
        setLoading(false);
      }
    },
    [announce, language, sessionId, speakAndResume, speechRate]
  );

  const handleSttError = useCallback(
    (msg) => {
      if (msg.toLowerCase().includes('permission')) {
        autoConversationRef.current = false;
        window.clearTimeout(autoListenTimerRef.current);
        setWarning(msg);
        return;
      }
      setWarning(msg);
      speakAndResume(msg, { language, rate: speechRate });
    },
    [language, speakAndResume, speechRate]
  );

  const { supported, listening, interimText, startListening, stopListening } = useSpeechRecognition({
    language,
    onFinalResult: sendCommand,
    onError: handleSttError,
    onEnd: scheduleAutomaticListening,
  });
  startListeningRef.current = startListening;
  stopListeningRef.current = stopListening;

  useEffect(() => {
    if (greetingStartedRef.current) return;
    greetingStartedRef.current = true;
    speakAndResume(GREETING, {
      language,
      rate: speechRate,
      onError: (event) => {
        if (event?.error === 'canceled' || event?.error === 'interrupted') return;
        setWarning(
          'Automatic speech playback was blocked. Allow audio in your browser, or use the microphone button to continue.'
        );
      },
    });
  }, [language, speakAndResume, speechRate]);

  const toggleListening = useCallback(() => {
    if (listening) {
      autoConversationRef.current = false;
      window.clearTimeout(autoListenTimerRef.current);
      stopListening();
    } else {
      autoConversationRef.current = true;
      startListening();
    }
  }, [listening, startListening, stopListening]);

  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = document.activeElement?.tagName?.toLowerCase();
      const typing = tag === 'input' || tag === 'textarea' || tag === 'select';
      if (e.code === 'Escape') {
        stopSpeaking();
      } else if (e.code === 'Space' && !typing) {
        e.preventDefault();
        toggleListening();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [stopSpeaking, toggleListening]);

  return (
    <div className={`app-shell ${messages.length > 1 ? 'has-conversation' : ''}`}>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <header className="app-header">
        <div className="brand-lockup">
          <h1>VOICECART</h1>
          <p>AI SHOPPING ASSISTANT</p>
        </div>
        <div className="header-account-controls">
          <div className="language-switch" role="group" aria-label="Language">
            <button
              type="button"
              className={`language-option ${language === 'en-IN' ? 'active' : ''}`}
              aria-pressed={language === 'en-IN'}
              onClick={() => {
                setLanguage('en-IN');
                syncPreferences({ language: 'en-IN' });
              }}
            >
              English
            </button>
            <button
              type="button"
              className={`language-option ${language === 'ta-IN' ? 'active' : ''}`}
              aria-pressed={language === 'ta-IN'}
              onClick={() => {
                setLanguage('ta-IN');
                syncPreferences({ language: 'ta-IN' });
              }}
            >
              தமிழ்
            </button>
          </div>
          <button
            className="account-sign-out"
            type="button"
            onClick={handleSignOut}
            disabled={signingOut}
          >
            {signingOut ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
      </header>

      <section className="hero" aria-labelledby="hero-heading">
        <h2 id="hero-heading">What would you like to buy?</h2>
        <p>Speak or type. This is a demo store, so no real orders are placed.</p>
      </section>

      <main id="main-content" className="main-grid">
        {warning && (
          <div className="alert-banner" role="alert" aria-live="assertive">
            {warning}
          </div>
        )}

        {checkoutState?.cart && (
          <section aria-labelledby="voice-cart-heading" className="card voice-cart-summary">
            <h2 id="voice-cart-heading">Cart &amp; Checkout</h2>
            {checkoutState.cart.items.length === 0 ? (
              <p className="muted">Your cart is empty.</p>
            ) : (
              <>
                <p>{checkoutState.cart.item_count} item(s) in your ElectroMart cart.</p>
                <p><strong>Total: ₹{checkoutState.cart.total.toLocaleString('en-IN')}</strong></p>
                <p className="muted">
                  Checkout stage: {checkoutState.stage}
                  {checkoutState.payment_method ? ` · Payment: ${checkoutState.payment_method}` : ''}
                </p>
              </>
            )}
          </section>
        )}

        <section aria-labelledby="automation-status-heading" className="card">
          <h2 id="automation-status-heading">ElectroMart Browser Automation Status</h2>
          <p aria-live="polite">
            <strong>Last Browser Action:</strong> <span className="status-badge">{lastAction}</span>
          </p>
          <p className="muted">
            VoiceCart AI drives the separate ElectroMart store in a dedicated browser window.
          </p>
        </section>

        <section aria-labelledby="transcript-heading" className="card transcript-card">
          <h2 id="transcript-heading">Conversation Transcript</h2>
          <div
            ref={transcriptLogRef}
            className="transcript-log"
            aria-live="polite"
            onScroll={handleTranscriptScroll}
            onWheel={stopTranscriptAutoScroll}
            onTouchStart={stopTranscriptAutoScroll}
            onPointerDown={stopTranscriptAutoScroll}
          >
            {messages.map((m, idx) => (
              <p key={idx} className={`msg msg-${m.role}`}>
                <strong>{m.role === 'user' ? 'You' : 'VoiceCart AI'}:</strong> {m.text}
              </p>
            ))}
          </div>
          {showScrollToBottom && (
            <button
              type="button"
              className="scroll-to-bottom"
              aria-label="Scroll to latest message"
              onClick={scrollTranscriptToBottom}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 4v15m-6-6 6 6 6-6" />
              </svg>
            </button>
          )}
        </section>
      </main>

      <VoiceControls
        speechRate={speechRate}
        onSpeechRateChange={(val) => {
          setSpeechRate(val);
          syncPreferences({ speech_rate: val });
        }}
        listening={listening}
        sttSupported={supported}
        onToggleListening={toggleListening}
        onStopSpeaking={stopSpeaking}
        interimText={interimText}
        textInput={textInput}
        onTextInputChange={setTextInput}
        onSubmitText={(e) => {
          e.preventDefault();
          const val = textInput;
          setTextInput('');
          sendCommand(val);
        }}
        loading={loading}
      />
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(null);
  const [checkingSession, setCheckingSession] = useState(true);

  useEffect(() => {
    let active = true;
    fetch('/api/user/session')
      .then(async (response) => {
        if (response.status === 401) {
          window.location.replace('/');
          return null;
        }
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Could not verify user session.');
        return data;
      })
      .then((session) => {
        if (!active || !session) return;
        localStorage.setItem('voicecart-user-session-id', session.id);
        setUser(session);
      })
      .catch(() => {
        if (active) window.location.replace('/');
      })
      .finally(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (checkingSession || !user) return null;
  return <VoiceCartDashboard sessionId={user.id} />;
}
