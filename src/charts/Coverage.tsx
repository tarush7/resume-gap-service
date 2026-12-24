import { levels, type Level } from "../domain/model";
import { Chart } from "./Chart";
import { colors, tip } from "./theme";

export function Coverage({
  counts,
  onSelect,
}: {
  counts: number[];
  onSelect: (level: Level) => void;
}) {
  const total = counts.reduce((a, b) => a + b, 0);
  return (
    <Chart
      height={180}
      label="Resume evidence for skills requested by employers"
      onSelect={(index) => onSelect(levels[index])}
      option={{
        tooltip: { ...tip, formatter: "{b} · {c} skills" },
        series: [
          {
            type: "pie",
            radius: ["70%", "93%"],
            startAngle: 90,
            label: { show: false },
            emphasis: { scaleSize: 3 },
            padAngle: 2,
            itemStyle: { borderRadius: 6 },
            data: levels.map((name, i) => ({
              name,
              value: counts[i],
              itemStyle: { color: colors[i] },
            })),
          },
        ],
      }}
    >
      <div className="center">
        <strong>
          {counts[0]}
          <small>/{total}</small>
        </strong>
        <span>Skills found</span>
      </div>
    </Chart>
  );
}
