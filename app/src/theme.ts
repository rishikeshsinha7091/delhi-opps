import type { Domain } from './types';

export const colors = {
  bg: '#F4F6FA',
  card: '#FFFFFF',
  border: '#E3E7EE',
  text: '#111827',
  muted: '#6B7280',
  faint: '#9CA3AF',
  accent: '#3056D3',
  accentSoft: '#E8EEFF',
  track: '#E6E9F0',
  warnBg: '#FFF4DB',
  warnText: '#8A5A00',
  danger: '#C0362C',
  dangerSoft: '#FDECEA',
  success: '#1E8E5A',
  successSoft: '#E3F5EC',
  backdrop: 'rgba(17, 24, 39, 0.45)',
};

/** One colour per domain, used for the small label and dot on each card. */
export const domainColor: Record<Domain, string> = {
  vlsi: '#3056D3',
  embedded: '#0E8A7E',
  edge_ai: '#7A4CD9',
  semiconductor_other: '#B4572E',
};

/** Cap how far the phone's font-size setting can enlarge compact controls. */
export const CONTROL_FONT_SCALE = 1.25;
