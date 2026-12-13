// Adapted from EVA-UI (https://www.ff.bio/r/eva-countdown.json)
// Custom beveled 7-segment display modeled after Evangelion Active Time Remaining numerals.

const DIGIT_MAP: Record<string, number> = {
  '0': 0b0111111,
  '1': 0b0000110,
  '2': 0b1011011,
  '3': 0b1001111,
  '4': 0b1100110,
  '5': 0b1101101,
  '6': 0b1111101,
  '7': 0b0000111,
  '8': 0b1111111,
  '9': 0b1101111,
  '-': 0b1000000,
  ' ': 0b0000000,
};

const SEG_POLYS: string[] = [
  '8,2 48,2 40,14 16,14',
  '51,5 54,10 54,46 47,49 41,42 42,16',
  '47,51 54,54 54,90 51,95 42,84 41,58',
  '16,86 40,86 48,98 8,98',
  '9,51 15,58 14,84 5,95 2,90 2,54',
  '5,5 14,16 15,42 9,49 2,46 2,10',
  '11,50 18,43 38,43 45,50 38,57 18,57',
];

function SevenSegChar({
  ch,
  x,
  scale = 1,
  yOff = 0,
}: {
  ch: string;
  x: number;
  scale?: number;
  yOff?: number;
}) {
  if (ch === ':') {
    return (
      <g transform={`translate(${x}, ${yOff}) scale(${scale})`}>
        <circle cx={9} cy={31} r={5.2} className="eva-7seg-on" />
        <circle cx={9} cy={69} r={5.2} className="eva-7seg-on" />
      </g>
    );
  }
  if (ch === '.' || ch === ',') {
    return (
      <g transform={`translate(${x}, ${yOff}) scale(${scale})`}>
        <circle cx={8} cy={91} r={5.4} className="eva-7seg-on" />
      </g>
    );
  }
  const mask = DIGIT_MAP[ch] ?? 0;
  return (
    <g transform={`translate(${x}, ${yOff}) scale(${scale})`}>
      {SEG_POLYS.map((pts, i) => (
        <polygon
          key={i}
          points={pts}
          className={(mask & (1 << i)) !== 0 ? 'eva-7seg-on' : 'eva-7seg-off'}
        />
      ))}
    </g>
  );
}

export function EvaSevenSeg({
  value,
  className,
  ariaLabel,
}: {
  value: string;
  className?: string;
  ariaLabel?: string;
}) {
  const chars = value.split('');
  let cursor = 6;
  const items = chars.map((ch) => {
    const x = cursor;
    const isNarrow = ch === ':' || ch === '.' || ch === ',';
    cursor += isNarrow ? 22 : 62;
    return { ch, x };
  });
  const totalW = Math.max(80, cursor + 12);
  return (
    <svg
      viewBox={`0 0 ${totalW} 104`}
      className={['eva-7seg', className].filter(Boolean).join(' ')}
      aria-label={ariaLabel || value}
      role="img"
      preserveAspectRatio="xMidYMid meet"
    >
      <g key={value} className="digit-roll" transform="translate(8, 2) skewX(-6)">
        {items.map((it, idx) => (
          <SevenSegChar key={idx} ch={it.ch} x={it.x} />
        ))}
      </g>
    </svg>
  );
}
