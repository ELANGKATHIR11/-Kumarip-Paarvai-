import type {Lang} from '../types/domain';
import {en} from './en';
import {ta, type I18nDict} from './ta';

export const dictionaries: Record<Lang, I18nDict> = {
  ta,
  en,
};

export function getDict(lang: Lang): I18nDict {
  return dictionaries[lang] ?? ta;
}

export {ta, en};
export type {I18nDict};
