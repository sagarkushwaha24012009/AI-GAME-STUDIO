import React, { useMemo, useState } from "react";

interface VirtualListProps<T> {
  items: T[];
  itemHeight: number;
  height: number;
  renderItem: (item: T, index: number) => React.ReactNode;
  emptyText?: string;
}

/** Lightweight fixed-height windowed virtual list for 10k+ log lines (Ch. 10.6). */
export function VirtualList<T>({
  items,
  itemHeight,
  height,
  renderItem,
  emptyText = "No items",
}: VirtualListProps<T>) {
  const [scrollTop, setScrollTop] = useState(0);
  const overscan = 5;

  const { startIndex, endIndex, totalHeight, offsetY } = useMemo(() => {
    const total = items.length * itemHeight;
    const visibleCount = Math.ceil(height / itemHeight);
    const start = Math.max(0, Math.floor(scrollTop / itemHeight) - overscan);
    const end = Math.min(items.length, start + visibleCount + overscan * 2);
    return {
      startIndex: start,
      endIndex: end,
      totalHeight: total,
      offsetY: start * itemHeight,
    };
  }, [items.length, itemHeight, height, scrollTop]);

  if (items.length === 0) {
    return (
      <div className="muted" style={{ padding: 12 }}>
        {emptyText}
      </div>
    );
  }

  const slice = items.slice(startIndex, endIndex);

  return (
    <div
      role="list"
      onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
      style={{
        height,
        overflowY: "auto",
        position: "relative",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius)",
        background: "var(--surface)",
      }}
    >
      <div style={{ height: totalHeight, position: "relative" }}>
        <div style={{ transform: `translateY(${offsetY}px)` }}>
          {slice.map((item, idx) => (
            <div
              key={startIndex + idx}
              role="listitem"
              style={{
                height: itemHeight,
                display: "flex",
                alignItems: "center",
                padding: "0 10px",
                borderBottom: "1px solid #f0f2f5",
              }}
            >
              {renderItem(item, startIndex + idx)}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
