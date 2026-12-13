import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";
import { VirtualList } from "./components/VirtualList";

describe("UAGS UI Shell", () => {
  it("renders accessible navigation and switches screens", () => {
    render(<App />);
    expect(screen.getByText("Universal AI Game Studio")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Primary Navigation" });
    expect(nav).toBeInTheDocument();

    fireEvent.click(screen.getByText("Workflows"));
    expect(screen.getByText("DAG Workflows & 17-Rule Validator")).toBeInTheDocument();
  });

  it("virtualizes large item lists without rendering every row into DOM", () => {
    const items = Array.from({ length: 10000 }, (_, i) => `log-line-${i}`);
    render(
      <VirtualList
        items={items}
        itemHeight={25}
        height={250}
        renderItem={(it) => <span>{it}</span>}
      />
    );
    const rendered = screen.getAllByRole("listitem");
    expect(rendered.length).toBeLessThan(40);
    expect(screen.getByText("log-line-0")).toBeInTheDocument();
  });
});
