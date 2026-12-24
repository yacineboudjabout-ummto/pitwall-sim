"use client";

import { useEffect, useRef } from "react";
import Plotly from "plotly.js-basic-dist-min";
import { THEME } from "@/lib/theme";

const { chalk: INK, mist: MIST } = THEME;
const axis = {
  gridcolor: THEME.grid,
  zerolinecolor: THEME.edge,
  linecolor: THEME.edge,
  tickfont: { color: MIST },
  title: { font: { color: MIST } },
  fixedrange: true,
};

/** A Plotly chart in the app's colours. `summary` tells screen readers what it shows. */
export function Plot({
  data,
  x,
  y,
  summary,
  height = 300,
  layout = {},
}: {
  data: object[];
  x: string;
  y: string;
  summary: string;
  height?: number;
  layout?: { xaxis?: object; yaxis?: object; [key: string]: unknown };
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const { xaxis, yaxis, ...rest } = layout;
    void Plotly.react(
      element,
      data,
      {
        height,
        margin: { l: 52, r: 12, t: 12, b: 46 },
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: {
          family: "'Sofia Sans Variable', sans-serif",
          color: INK,
          size: 13,
        },
        showlegend: false,
        hoverlabel: { bgcolor: INK, font: { color: THEME.tarmac } },
        ...rest,
        xaxis: { ...axis, ...xaxis, title: { ...axis.title, text: x } },
        yaxis: { ...axis, ...yaxis, title: { ...axis.title, text: y } },
      },
      { displayModeBar: false, responsive: true },
    );
  }, [data, height, layout, x, y]);
  useEffect(() => {
    const element = box.current;
    return () => {
      if (element) Plotly.purge(element);
    };
  }, []);
  return <div ref={box} role="img" aria-label={summary} className="w-full" />;
}
