import React, { useEffect, useState } from 'react';
import { Sparkles, Star } from 'lucide-react';
import './Tara.css';
import { TARA_ANIMATION_CLASSES, TARA_EXPRESSION_ASSETS } from './taraAnimations';
import { TaraProps } from './taraTypes';

export const TaraArtworkFallback: React.FC = () => (
  <span className="tara-placeholder" aria-hidden="true">
    <span className="tara-placeholder-star"><Star size={18} fill="currentColor" /></span>
    <Sparkles className="tara-placeholder-sparkle" size={17} aria-hidden="true" />
    <span className="tara-placeholder-copy">Tara artwork unavailable</span>
    <span className="tara-placeholder-note">check the bundled expression asset</span>
  </span>
);

function usePageVisible(): boolean {
  const [visible, setVisible] = useState(() =>
    typeof document === 'undefined' ? true : document.visibilityState !== 'hidden'
  );
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const onChange = () => setVisible(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', onChange);
    return () => document.removeEventListener('visibilitychange', onChange);
  }, []);
  return visible;
}

/** Reusable Tara visual using the bundled expression artwork. */
export const Tara: React.FC<TaraProps> = ({
  expression = 'happy',
  animation = 'idle',
  size = 'medium',
  message,
  interactive = false,
  animated = true,
  assetSrc,
  label = 'Tara, your GharWise companion',
  onInteract,
  className = '',
}) => {
  const [interactionOpen, setInteractionOpen] = useState(false);
  const [assetState, setAssetState] = useState<'primary' | 'missing'>('primary');
  const pageVisible = usePageVisible();
  const selectedAsset = assetSrc || TARA_EXPRESSION_ASSETS[expression];
  useEffect(() => setAssetState('primary'), [expression, selectedAsset]);
  const displayedAsset = assetState === 'primary' ? selectedAsset : null;
  const motionClass = animated ? TARA_ANIMATION_CLASSES[animation] : 'tara-motion-still';
  const pausedClass = animated && !pageVisible ? ' tara-motion-paused' : '';
  const openEyedExpression = ['thinking', 'alert', 'curious', 'concerned', 'goodbye', 'sassy'].includes(expression);
  const showSparkles = animated && pageVisible && (animation === 'celebrate' || animation === 'bounce' || animation === 'wave');

  const visual = (
    <span className={`tara-motion ${motionClass}${pausedClass}`}>
      <span className={`tara-visual tara-size-${size} tara-expression-${expression}`}>
        <span className="tara-body">
          {displayedAsset ? (
            <img
              className="tara-artwork"
              src={displayedAsset}
              alt=""
              aria-hidden="true"
              decoding="async"
              onError={() => setAssetState('missing')}
            />
          ) : (
            <TaraArtworkFallback />
          )}
          {animated && openEyedExpression && <>
            <span className="tara-blink-lid tara-blink-left" aria-hidden="true" />
            <span className="tara-blink-lid tara-blink-right" aria-hidden="true" />
          </>}
        </span>
        {animated && expression === 'thinking' && (
          <span className="tara-thinking-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
        )}
      </span>
      {showSparkles && <span className="tara-sparkles" aria-hidden="true">✦　✧　✦</span>}
    </span>
  );

  return (
    <span className={`tara-component ${className}`} data-expression={expression} data-animation={animation}>
      {interactive ? (
        <button
          type="button"
          className="tara-interactive"
          aria-label={label}
          aria-expanded={Boolean(message) || interactionOpen}
          onClick={() => {
            setInteractionOpen((open) => !open);
            onInteract?.();
          }}
        >
          {visual}
        </button>
      ) : visual}
      {(message || (interactive && interactionOpen)) && (
        <span className="tara-message" role={interactive ? 'status' : undefined}>
          {message || 'Hi! I’m Tara. I’m here to help your household stay organised.'}
        </span>
      )}
    </span>
  );
};

export default Tara;
