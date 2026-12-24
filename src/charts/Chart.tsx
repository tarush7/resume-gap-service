import { Component, lazy, Suspense, type ReactNode } from "react";
import type { CanvasProps } from "./ChartCanvas";

const ChartCanvas = lazy(() => import("./ChartCanvas"));
interface ChartProps extends CanvasProps {
  children?: ReactNode;
  height?: number;
}

// Keep the surrounding controls usable even if the chart bundle fails to load.
export class Chart extends Component<ChartProps> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    const { children, height, ...canvas } = this.props;
    if (this.state.failed)
      return (
        <div className="empty" role="alert">
          Couldn’t load this chart.
          <button className="btn" onClick={() => window.location.reload()}>
            Reload page
          </button>
        </div>
      );

    return (
      <div className="visual" style={{ height }}>
        <Suspense
          fallback={
            <div className="center" role="status">
              <span>Loading chart…</span>
            </div>
          }
        >
          <ChartCanvas {...canvas} />
          {children}
        </Suspense>
      </div>
    );
  }
}
