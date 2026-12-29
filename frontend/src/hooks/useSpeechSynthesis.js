import { useCallback, useState } from 'react';

export function useSpeechSynthesis() {
  const [speaking, setSpeaking] = useState(false);

  const speak = useCallback((text, { language = 'en-IN', rate = 1.0, onEnd, onError } = {}) => {
    if (typeof window === 'undefined' || !window.speechSynthesis || !text) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = language;
    utter.rate = rate;

    const voices = window.speechSynthesis.getVoices();
    const exactVoice = voices.find((v) => v.lang.toLowerCase() === language.toLowerCase());
    const langPrefixVoice = voices.find((v) =>
      v.lang.toLowerCase().startsWith(language.split('-')[0].toLowerCase())
    );
    if (exactVoice || langPrefixVoice) {
      utter.voice = exactVoice || langPrefixVoice;
    }

    utter.onstart = () => setSpeaking(true);
    utter.onend = () => {
      setSpeaking(false);
      onEnd?.();
    };
    utter.onerror = (event) => {
      setSpeaking(false);
      onError?.(event);
    };
    window.speechSynthesis.speak(utter);
  }, []);

  const stopSpeaking = useCallback(() => {
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
    }
  }, []);

  return { speaking, speak, stopSpeaking };
}
