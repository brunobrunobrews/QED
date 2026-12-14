import { useEffect, useRef, useState, type ReactNode } from 'react';

/** Lays its items out as a honeycomb: pointy-top hexagons tiling the plane,
 *  every other row shifted by half a cell. The number of columns follows the
 *  container's width. Each item is clipped to a hexagon with a border. */
interface HexHiveProps<T> {
  items: T[];
  keyOf: (item: T) => string;
  render: (item: T) => ReactNode;
  /** Props for the clickable cell of each item. */
  cellProps: (item: T) => { onClick: () => void; className?: string; 'data-state'?: string; title?: string };
  /** Target cell width in pixels; cells shrink a little to fit the row. */
  cellWidth?: number;
  gap?: number;
}

const ROOT3 = Math.sqrt(3);

export function HexHive<T>({ items, keyOf, render, cellProps, cellWidth = 216, gap = 6 }: HexHiveProps<T>) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  // Columns that fit with the half-cell shift of odd rows.
  const cols = Math.max(1, Math.min(items.length, Math.floor((width - cellWidth / 2) / (cellWidth + gap)) || 1));
  const shifted = items.length > cols;
  const w = Math.min(cellWidth, (width - (shifted ? cellWidth / 2 : 0) - gap * (cols - 1)) / cols || cellWidth);
  const h = (w * 2) / ROOT3;
  const stepX = w + gap;
  const stepY = h * 0.75 + gap * (ROOT3 / 2);
  const rows = Math.ceil(items.length / cols);
  const usedW = cols * stepX - gap + (shifted ? stepX / 2 : 0);
  const left = Math.max(0, (width - usedW) / 2);
  const height = rows ? (rows - 1) * stepY + h : 0;

  return (
    <div ref={ref} className="hex-hive" style={{ height }}>
      {width
        ? items.map((item, i) => {
            const row = Math.floor(i / cols);
            const col = i % cols;
            const { className, ...rest } = cellProps(item);
            return (
              <div
                key={keyOf(item)}
                className="hex-slot"
                style={{
                  left: left + col * stepX + (row % 2 ? stepX / 2 : 0),
                  top: row * stepY,
                  width: w,
                  height: h,
                }}
              >
                <button type="button" className={`hex-cell${className ? ` ${className}` : ''}`} {...rest}>
                  <span className="hex-face">{render(item)}</span>
                </button>
              </div>
            );
          })
        : null}
    </div>
  );
}
