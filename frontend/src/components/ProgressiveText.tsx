import { useEffect, useRef, useState } from 'react';

const segmenter = new Intl.Segmenter('vi', { granularity: 'grapheme' });
export function revealText(text: string, elapsed: number): string {
  const characters = Array.from(segmenter.segment(text), (part) => part.segment);
  const count =
    Math.floor(Math.max(0, elapsed) / 24) * Math.max(1, Math.ceil(characters.length / 180));
  return characters.slice(0, count).join('');
}

export function ProgressiveText({
  text,
  animate = false,
  onComplete,
  onProgress,
}: {
  text: string;
  animate?: boolean;
  onComplete?: () => void;
  onProgress?: () => void;
}) {
  const [visible, setVisible] = useState(animate ? '' : text);
  const callbacks = useRef({ onComplete, onProgress });
  callbacks.current = { onComplete, onProgress };
  useEffect(() => {
    if (!animate || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setVisible(text);
      callbacks.current.onComplete?.();
      return;
    }
    setVisible('');
    const started = performance.now();
    let frame: number;
    const tick = (now: number) => {
      const next = revealText(text, now - started);
      setVisible(next);
      if (next === text) callbacks.current.onComplete?.();
      else frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [text, animate]);
  useEffect(() => {
    callbacks.current.onProgress?.();
  }, [visible]);
  return (
    <p className="answer-text">
      <span className="sr-only">{text}</span>
      <span aria-hidden="true">
        {visible}
        {visible !== text && <span className="typing-cursor">▍</span>}
      </span>
    </p>
  );
}
