import rawTags from './nerTags.json';

export const NER_TAGS = rawTags;

export const NER_TAG_MAP = Object.fromEntries(
  rawTags.map((item) => [item.tag, item])
);

export const APPROVED_TAG_CODES = rawTags.map((item) => item.tag);

export function getTagStyle(tagCode) {
  const info = NER_TAG_MAP[tagCode];
  if (!info) {
    return {
      color: '#64748b',
      backgroundColor: '#f8fafc',
      borderColor: '#cbd5e1',
    };
  }
  return {
    color: info.color,
    backgroundColor: info.bg,
    borderColor: info.border,
  };
}
