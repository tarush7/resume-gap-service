import type { ECharts } from "echarts/core";
import type { DailyActivity } from "../domain/model";
import { dateLabel } from "../domain/dates";
import { Chart } from "./Chart";
import { axis, tip, colors } from "./theme";

interface Props {
  daily: DailyActivity[];
  mode: "line" | "bar";
  onSelect: (date: string, metric: number) => void;
}

export function Activity({ daily, mode, onSelect }: Props) {
  const labels = ["Discovered", "Strong fit", "Shortlisted"];
  const dates = daily.map((d) => dateLabel(d.date));
  // A click anywhere in the column selects discoveries unless it is close to a line.
  function chooseDate(chart: ECharts, point: number[]) {
    const index = chart.convertFromPixel({ xAxisIndex: 0 }, point[0]);
    if (!daily[index]) return;
    const distances = daily[index].counts.map((value) =>
      Math.abs(chart.convertToPixel({ yAxisIndex: 0 }, value) - point[1]),
    );
    const nearest = Math.min(...distances);
    onSelect(daily[index].date, nearest <= 11 ? distances.indexOf(nearest) : 0);
  }
  return (
    <Chart
      label="Daily job discoveries, strong fits and shortlists"
      plotClick={mode === "line" ? chooseDate : undefined}
      onSelect={(index, series) => onSelect(daily[index].date, series)}
      option={{
        grid: { left: 32, right: 22, top: 12, bottom: 32 },
        tooltip: {
          ...tip,
          trigger: "axis",
          axisPointer: {
            type: "line",
            lineStyle: { color: "#a6a0cb", type: "dashed" },
          },
        },
        xAxis: {
          type: "category",
          data: dates,
          boundaryGap: mode === "bar",
          axisTick: { show: false },
          axisLine: { show: false },
          axisLabel: {
            ...axis,
            hideOverlap: true,
            showMaxLabel: true,
            interval: "auto",
          },
        },
        yAxis: {
          type: "value",
          minInterval: 1,
          splitNumber: 4,
          axisLabel: axis,
          splitLine: { lineStyle: { color: "#e9eaf1", type: "dashed" } },
        },
        series: labels.map((name, i) => ({
          name,
          type: mode,
          smooth: 0.33,
          symbol: "circle",
          symbolSize: 7,
          showSymbol: false,
          barMaxWidth: 15,
          data: daily.map((d) => d.counts[i]),
          itemStyle: { color: colors[i], borderRadius: [4, 4, 0, 0] },
          lineStyle: { width: 2.8 },
          areaStyle:
            mode === "line" && i < 2
              ? {
                  color: {
                    type: "linear" as const,
                    x: 0,
                    y: 0,
                    x2: 0,
                    y2: 1,
                    colorStops: [
                      { offset: 0, color: colors[i] + (i ? "30" : "52") },
                      { offset: 1, color: colors[i] + "02" },
                    ],
                  },
                }
              : undefined,
        })),
      }}
    />
  );
}
