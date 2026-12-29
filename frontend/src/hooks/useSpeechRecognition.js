import { useCallback, useEffect, useRef, useState } from 'react';

export function useSpeechRecognition({ language, onFinalResult, onError, onEnd }) {
  const [listening, setListening] = useState(false);
  const [interimText, setInterimText] = useState('');
  const recognitionRef = useRef(null);

  const supported =
    typeof window !== 'undefined' &&
    Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  useEffect(() => {
    if (!supported) return;
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new SpeechRecognition();
    rec.lang = language;
    rec.interimResults = true;
    rec.continuous = false;

    rec.onresult = (event) => {
      let interim = '';
      let finalTranscript = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const res = event.results[i];
        if (res.isFinal) {
          finalTranscript += res[0].transcript;
        } else {
          interim += res[0].transcript;
        }
      }
      setInterimText(interim);
      if (finalTranscript.trim()) {
        setInterimText('');
        onFinalResult(finalTranscript.trim());
      }
    };

    rec.onerror = (event) => {
      setListening(false);
      setInterimText('');
      if (event.error !== 'no-speech' && event.error !== 'aborted') {
        const message =
          event.error === 'not-allowed' || event.error === 'service-not-allowed'
            ? 'Microphone permission was denied. Allow microphone access in your browser settings, then use the microphone button to continue.'
            : `Microphone error: ${event.error}`;
        onError?.(message);
      }
    };

    rec.onend = () => {
      setListening(false);
      onEnd?.();
    };

    recognitionRef.current = rec;
    return () => {
      try {
        rec.stop();
      } catch {
        // ignore stop errors on unmount
      }
    };
  }, [language, onEnd, onFinalResult, onError, supported]);

  const startListening = useCallback(() => {
    if (!recognitionRef.current) return;
    try {
      window.speechSynthesis?.cancel();
      setInterimText('');
      recognitionRef.current.start();
      setListening(true);
    } catch (error) {
      setListening(false);
      if (error?.name === 'NotAllowedError') {
        onError?.(
          'Microphone permission was denied. Allow microphone access in your browser settings, then use the microphone button to continue.'
        );
      } else if (error?.name !== 'InvalidStateError') {
        onError?.('Microphone could not be started. Use the microphone button to try again.');
      }
    }
  }, [onError]);

  const stopListening = useCallback(() => {
    if (!recognitionRef.current) return;
    try {
      recognitionRef.current.stop();
    } finally {
      setListening(false);
    }
  }, []);

  return { supported, listening, interimText, startListening, stopListening };
}
