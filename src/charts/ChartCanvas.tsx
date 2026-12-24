import { useEffect, useLayoutEffect, useRef } from "react";
import * as ec from "echarts/core";
import {
  LineChart,
  BarChart,
  PieChart,
  type LineSeriesOption,
  type BarSeriesOption,
  type PieSeriesOption,
} from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  type GridComponentOption,
  type TooltipComponentOption,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

ec.use([
  LineChart,
  BarChart,
  PieChart,
  GridComponent,
  TooltipComponent,
  CanvasRenderer,
]);

type Option = ec.ComposeOption<
  | LineSeriesOption
  | BarSeriesOption
  | PieSeriesOption
  | GridComponentOption
  | TooltipComponentOption
>;
export interface CanvasProps {
  option: Option;
  onSelect: (dataIndex: number, seriesIndex: number) => void;
  label: string;
  plotClick?: (chart: ec.ECharts, point: number[]) => void;
}

export default function ChartCanvas({
  option,
  onSelect,
  label,
  plotClick,
}: CanvasProps) {
  const node = useRef<HTMLDivElement>(null);
  const instance = useRef<ec.ECharts | null>(null);
  const handler = useRef({ onSelect, plotClick });
  useLayoutEffect(() => {
    handler.current = { onSelect, plotClick };
  }, [onSelect, plotClick]);

  useEffect(() => {
    const container = node.current!;
    const chart = ec.init(container);
    instance.current = chart;
    chart.on("click", (p) => {
      if (!handler.current.plotClick && p.componentType === "series")
        handler.current.onSelect(p.dataIndex, p.seriesIndex ?? 0);
    });
    chart.getZr().on("click", (event) => {
      const point = [event.offsetX, event.offsetY];
      if (
        handler.current.plotClick &&
        chart.containPixel({ gridIndex: 0 }, point)
      )
        handler.current.plotClick(chart, point);
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(container);
    return () => {
      observer.disconnect();
      chart.dispose();
      instance.current = null;
    };
  }, []);

  useEffect(() => {
    instance.current?.setOption(
      { animationDuration: 430, animationDurationUpdate: 230, ...option },
      { notMerge: true },
    );
  }, [option]);

  return <div ref={node} className="chart" role="img" aria-label={label} />;
}
