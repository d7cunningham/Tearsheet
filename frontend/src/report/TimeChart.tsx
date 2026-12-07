import {
  AreaSeries,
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
  /** The least height in pixels on a small screen. It grows with the screen and its tile. */
  height: number;
  label: string;
  log?: boolean;
  /** Fill between the emphasised line and zero. */
  fill?: boolean;
  /** The chart library's licence asks for its logo once per page. */
  logo?: boolean;
}

const COLORS = { gain: "#00c805", loss: "#ff3b3b", quiet: "#8f9399", grid: "rgba(255, 255, 255, 0.055)", axis: "#989ca3" };
const WASH = {
  gain: ["rgba(0, 200, 5, 0.34)", "rgba(0, 200, 5, 0)"],
  loss: ["rgba(255, 59, 59, 0.34)", "rgba(255, 59, 59, 0)"],
} as const;

/** The size of text in the stylesheet, which a canvas doesn't inherit. */
export const rem = () => Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 13;

/** The main line is red if it ended lower than it began, or if it is filled and goes below zero. */
function toneOf(line: Line | undefined, fill: boolean): "gain" | "loss" {
  const [first = 0, last = 0] = [line?.values[0], line?.values.at(-1)];
  return (fill ? Math.min(...(line?.values ?? [0])) < 0 : last < first) ? "loss" : "gain";
}

/** A zoomable time series chart. The legend above it follows the pointer. */
export function TimeChart({ dates, lines, format, height, label, log = false, fill = false, logo = false }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const tone = toneOf(lines.find((line) => line.emphasis), fill);

  useEffect(() => {
    if (!container.current) return;
    const created = createChart(container.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: COLORS.axis,
        fontFamily: '"Inter Variable", system-ui, sans-serif',
        fontSize: Math.round(rem() * 0.92),
        attributionLogo: logo,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: COLORS.grid } },
      // A fixed width keeps the time axes of stacked charts aligned.
      rightPriceScale: { borderVisible: false, minimumWidth: Math.round(rem() * 7.4) },
      timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true, minBarSpacing: 0.01 },
      crosshair: {
        horzLine: { visible: false, labelVisible: false },
        vertLine: { color: "#5d6167", style: LineStyle.Solid, labelVisible: false },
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
              topLineColor: COLORS[tone],
              bottomLineColor: COLORS[tone],
              topFillColor1: WASH[tone][0],
              topFillColor2: WASH[tone][1],
              bottomFillColor1: WASH[tone][1],
              bottomFillColor2: WASH[tone][0],
            })
          : line.emphasis
            ? created.addSeries(AreaSeries, {
                ...shared,
                lineColor: COLORS[tone],
                topColor: WASH[tone][0],
                bottomColor: WASH[tone][1],
              })
            : created.addSeries(LineSeries, {
                ...shared,
                color: COLORS.quiet,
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
  }, [dates, lines, format, fill, logo, tone]);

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
            <span className={`key ${line.emphasis ? tone : ""} ${line.dashed ? "dashed" : ""}`} aria-hidden="true" />
            {line.name}
            <strong>{format(line.values[shown] ?? 0)}</strong>
          </span>
        ))}
      </figcaption>
      <div className="chart-plot" style={{ minHeight: `${height / 15}rem` }}>
        <div ref={container} />
      </div>
    </figure>
  );
}
