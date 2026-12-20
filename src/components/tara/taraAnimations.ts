import { TaraAnimation, TaraExpression } from './taraTypes';
import taraHappy from '../../assets/tara/tara_happy.webp';
import taraThinking from '../../assets/tara/tara_thinking.webp';
import taraAlert from '../../assets/tara/tara_alert.webp';
import taraCelebrating from '../../assets/tara/tara_celebrating.webp';
import taraCurious from '../../assets/tara/tara_curious.webp';
import taraConcerned from '../../assets/tara/tara_concerned.webp';
import taraSleepy from '../../assets/tara/tara_sleepy.webp';
import taraWaving from '../../assets/tara/tara_waving.webp';
import taraSassy from '../../assets/tara/tara_sassy.webp';

export const TARA_EXPRESSION_LABELS: Record<TaraExpression, string> = {
  happy: 'happy',
  thinking: 'thinking',
  alert: 'alert',
  celebrating: 'celebrating',
  curious: 'curious',
  concerned: 'concerned',
  sleepy: 'sleepy',
  goodbye: 'waving goodbye',
  sassy: 'sassy',
};

export const TARA_EXPRESSION_ASSETS: Record<TaraExpression, string> = {
  happy: taraHappy,
  thinking: taraThinking,
  alert: taraAlert,
  celebrating: taraCelebrating,
  curious: taraCurious,
  concerned: taraConcerned,
  sleepy: taraSleepy,
  goodbye: taraWaving,
  sassy: taraSassy,
};

export const TARA_ANIMATION_CLASSES: Record<TaraAnimation, string> = {
  idle: 'tara-motion-idle',
  enter: 'tara-motion-enter',
  walk: 'tara-motion-walk',
  bounce: 'tara-motion-bounce',
  celebrate: 'tara-motion-celebrate',
  exit: 'tara-motion-exit',
  wave: 'tara-motion-wave',
  peek: 'tara-motion-peek',
};
