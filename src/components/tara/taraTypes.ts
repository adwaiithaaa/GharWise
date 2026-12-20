export type TaraExpression =
  | 'happy'
  | 'thinking'
  | 'alert'
  | 'celebrating'
  | 'curious'
  | 'concerned'
  | 'sleepy'
  | 'goodbye'
  | 'sassy';

export type TaraAnimation = 'idle' | 'enter' | 'walk' | 'bounce' | 'celebrate' | 'exit' | 'wave' | 'peek';
export type TaraSize = 'small' | 'medium' | 'large';

export interface TaraProps {
  expression?: TaraExpression;
  animation?: TaraAnimation;
  size?: TaraSize;
  message?: string;
  interactive?: boolean;
  animated?: boolean;
  /** Optional transparent artwork override. By default, the bundled expression asset is used. */
  assetSrc?: string;
  /** Accessible name used when Tara is interactive. */
  label?: string;
  onInteract?: () => void;
  className?: string;
}
