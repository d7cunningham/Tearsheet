import {
  BaselineSeries,
  ColorType,
  createChart,
  type IChartApi,
  LineSeries,
  LineStyle,
  PriceScaleMode,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { day } from "../format";

export interface Line {
  name: string;
  values: number[];
  emphasis: boolean;
  dashed?: boolean;
}

interface Props {
  dates: string[];
  lines: Line[];
  format: (value: number) => string;
  height: number;
  label: string;
  log?: boolean;
  /** Fill between the emphasised line and zero. */
  fill?: boolean;
  /** The chart library's licence asks for its logo once per page. */
  logo?: boolean;
}

const COLORS = { strong: "#1fd286", quiet: "#98a19c", grid: "#1a1e1c", axis: "#98a19c" };
const WASH = "rgba(31, 210, 134, 0.14)";

/** A zoomable time series chart. The legend above it follows the pointer. */
export function TimeChart({ dates, lines, format, height, label, log = false, fill = false, logo = false }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);

  useEffect(() => {
    if (!container.current) return;
    const created = createChart(container.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: COLORS.axis,
        fontFamily: '"Inter Variable", system-ui, sans-serif',
        fontSize: 12,
        attributionLogo: logo,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: COLORS.grid } },
      // A fixed width keeps the time axes of stacked charts aligned.
      rightPriceScale: { borderVisible: false, minimumWidth: 96 },
      timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true, minBarSpacing: 0.01 },
      crosshair: {
        horzLine: { visible: false, labelVisible: false },
        vertLine: { color: "#5a635e", style: LineStyle.Solid, labelVisible: false },
      },
      // Plain scrolling moves the page. Drag to pan and pinch to zoom.
      handleScroll: { mouseWheel: false },
      handleScale: { mouseWheel: false },
    });
    chart.current = created;

    const index = new Map(dates.map((date, i) => [date, i]));
    // The emphasised line is drawn last, so it stays on top.
    for (const line of [...lines].sort((a, b) => Number(a.emphasis) - Number(b.emphasis))) {
      const shared = {
        lineWidth: 2 as const,
        priceLineVisible: false,
        lastValueVisible: false,
        priceFormat: { type: "custom" as const, formatter: format, minMove: 0.0001 },
      };
      const series =
        fill && line.emphasis
          ? created.addSeries(BaselineSeries, {
              ...shared,
              baseValue: { type: "price", price: 0 },
              topLineColor: COLORS.strong,
              bottomLineColor: COLORS.strong,
              topFillColor1: WASH,
              topFillColor2: WASH,
              bottomFillColor1: WASH,
              bottomFillColor2: WASH,
            })
          : created.addSeries(LineSeries, {
              ...shared,
              color: line.emphasis ? COLORS.strong : COLORS.quiet,
              lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid,
            });
      series.setData(dates.map((time, i) => ({ time, value: line.values[i] ?? 0 })));
    }
    created.timeScale().fitContent();
    created.subscribeCrosshairMove((event) => {
      setHovered(event.time === undefined ? null : (index.get(String(event.time)) ?? null));
    });
    return () => {
      chart.current = null;
      created.remove();
    };
  }, [dates, lines, format, fill, logo]);

  useEffect(() => {
    chart.current?.priceScale("right").applyOptions({
      mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
    });
    // New labels can change the axis width, which would push the latest days out of view.
    const frame = requestAnimationFrame(() => chart.current?.timeScale().fitContent());
    return () => cancelAnimationFrame(frame);
  }, [log, dates, lines, format, fill, logo]);

  const shown = hovered ?? dates.length - 1;
  return (
    <figure className="chart" aria-label={label}>
      <figcaption className="legend">
        <span className="legend-date">{day(dates[shown] ?? "")}</span>
        {lines.map((line) => (
          <span key={line.name} className="legend-item">
            <span className={`key ${line.emphasis ? "strong" : ""} ${line.dashed ? "dashed" : ""}`} aria-hidden="true" />
            {line.name}
            <strong>{format(line.values[shown] ?? 0)}</strong>
          </span>
        ))}
      </figcaption>
      <div ref={container} style={{ height }} />
    </figure>
  );
}
