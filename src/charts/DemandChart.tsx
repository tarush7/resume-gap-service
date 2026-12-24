import type { RankedSkill } from "../domain/model";
import { Chart } from "./Chart";
import { axis, tip } from "./theme";

interface Props {
  ranked: RankedSkill[];
  total: number;
  select: (skill: RankedSkill) => void;
  selected: RankedSkill;
}

export function DemandChart({ ranked, total, select, selected }: Props) {
  return (
    <Chart
      height={ranked.length * 47 + 14}
      label="Jobs asking for each skill"
      onSelect={(index) => select(ranked[index])}
      option={{
        grid: { top: 6, bottom: 6, left: 123, right: 56 },
        tooltip: {
          ...tip,
          formatter: "{b} · {c} of " + total + " jobs",
        },
        xAxis: { type: "value", show: false, max: total },
        yAxis: {
          type: "category",
          inverse: true,
          axisLabel: { ...axis, color: "#333545", fontSize: 14 },
          data: ranked.map((s) => s.name),
          axisTick: { show: false },
          axisLine: { show: false },
        },
        series: [
          {
            type: "bar",
            barWidth: 15,
            showBackground: true,
            backgroundStyle: { color: "#f2f1fb", borderRadius: 7 },
            label: {
              show: true,
              position: "right",
              distance: 9,
              fontFamily: "inter",
              fontWeight: 600,
              color: "#3e3b5f",
              fontSize: 13,
              formatter: (p) =>
                Math.round((Number(p.value) / total) * 100) + "%",
            },
            data: ranked.map((s) => ({
              value: s.count,
              itemStyle: {
                borderRadius: 8,
                color: selected.id === s.id ? "#5036d4" : "#9184f4",
              },
            })),
          },
        ],
      }}
    />
  );
}
