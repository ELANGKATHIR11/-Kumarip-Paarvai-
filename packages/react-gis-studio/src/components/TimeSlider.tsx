import React from 'react';
import {Pause, Play} from 'lucide-react';
import {getDict, type Lang} from '@kkh25/shared-core';

interface TimeSliderProps {
  lang: Lang;
  years: number[];
  year: number;
  isPlaying: boolean;
  onSelectYear: (year: number) => void;
  onTogglePlay: () => void;
}

export const TimeSlider: React.FC<TimeSliderProps> = ({
  lang,
  years,
  year,
  isPlaying,
  onSelectYear,
  onTogglePlay,
}) => {
  const t = getDict(lang);
  if (years.length === 0) return null;

  return (
    <div
      className="pointer-events-auto bg-white/95 backdrop-blur-sm border border-[#E2E8F0] rounded-xl shadow-sm px-3.5 py-2 flex items-center gap-3"
      data-testid="gis-time-slider"
    >
      <button
        type="button"
        onClick={onTogglePlay}
        aria-label={isPlaying ? t.gis.pause : t.gis.play}
        className="w-9 h-9 rounded-lg bg-[#0F4C5C] hover:bg-[#0B3945] text-white flex items-center justify-center transition-colors shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-[#0F4C5C]"
      >
        {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4 ml-0.5" />}
      </button>

      <div className="flex flex-col gap-1">
        <span className="text-[11px] font-medium text-slate-500 leading-none">
          {t.gis.timeSliderLabel}
        </span>
        <div className="flex items-center gap-1" role="radiogroup" aria-label={t.gis.timeSliderLabel}>
          {years.map((y) => {
            const active = y === year;
            return (
              <button
                key={y}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => onSelectYear(y)}
                className={`px-2.5 py-1 rounded-md text-xs font-semibold tabular-nums transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F4C5C] ${
                  active
                    ? 'bg-[#0F4C5C] text-white shadow-xs'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                {y}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
