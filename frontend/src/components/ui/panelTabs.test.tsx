import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { Kpi, PanelTabs, Tabs } from "./index";

/** The kit pieces of design system-health-tabs (decisions 4, 17 and 25). */
describe("Tabs with an attention mark", () => {
  it("draws a status dot after the label with its words for a screen reader; no mark, no dot", () => {
    render(
      <Tabs
        label="Sections"
        items={[
          { href: "/a", label: "Alpha", active: true },
          { href: "/b", label: "Beta", active: false, mark: { tone: "danger", label: "Not Working" } },
          { href: "/c", label: "Gamma", active: false, mark: { tone: "warning", label: "Needs Attention" } },
        ]}
      />,
    );
    const nav = screen.getByRole("navigation", { name: "Sections" });
    expect(within(nav).getByRole("link", { name: "Beta (Not Working)" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Gamma (Needs Attention)" }).querySelector("[data-testid='status-dot']")!.className).toMatch(
      /dot-warn/,
    );
    expect(within(nav).getByRole("link", { name: "Beta (Not Working)" }).querySelector("[data-testid='status-dot']")!.className).toMatch(/dot-down/);
    expect(within(nav).getByRole("link", { name: "Alpha" }).querySelector("[data-testid='status-dot']")).toBeNull();
  });
});

function Harness() {
  const [active, setActive] = useState<"one" | "two" | "three">("one");
  return (
    <PanelTabs
      label="Groups"
      idPrefix="g"
      active={active}
      onSelect={setActive}
      tabs={[
        { key: "one", label: "One", count: "2/3", countLabel: "2 of 3 Working", mark: { tone: "warning", label: "Needs Attention" } },
        { key: "two", label: "Two", count: "1/1", countLabel: "1 of 1 Working" },
        { key: "three", label: "Three" },
      ]}
    >
      <p>{`panel ${active}`}</p>
    </PanelTabs>
  );
}

describe("PanelTabs", () => {
  it("a tablist with aria-controls, the short count hidden and its words read, and one panel", () => {
    render(<Harness />);
    const list = screen.getByRole("tablist", { name: "Groups" });
    const one = within(list).getByRole("tab", { name: "One (2 of 3 Working) (Needs Attention)" });
    expect(one).toHaveAttribute("aria-selected", "true");
    expect(one).toHaveAttribute("aria-controls", "g-panel-one");
    expect(one).toHaveAttribute("id", "g-tab-one");
    expect(within(one).getByText("2/3")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", "g-tab-one");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("panel one");
    expect(within(list).getByRole("tab", { name: /Two/ })).toHaveAttribute("tabindex", "-1");
  });

  it("arrow keys, Home and End move the choice and the focus", () => {
    render(<Harness />);
    const one = screen.getByRole("tab", { name: /One/ });
    one.focus();
    fireEvent.keyDown(one, { key: "ArrowLeft" });
    const three = screen.getByRole("tab", { name: "Three" });
    expect(three).toHaveAttribute("aria-selected", "true");
    expect(three).toHaveFocus();
    fireEvent.keyDown(three, { key: "Home" });
    expect(screen.getByRole("tab", { name: /One/ })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("tab", { name: /One/ }), { key: "ArrowRight" });
    expect(screen.getByRole("tabpanel")).toHaveTextContent("panel two");
    fireEvent.keyDown(screen.getByRole("tab", { name: /Two/ }), { key: "End" });
    expect(screen.getByRole("tab", { name: "Three" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("Kpi compact", () => {
  it("adds the compact size and keeps the label and value", () => {
    const { container } = render(<Kpi compact label="Indexed" value={12} />);
    const tile = container.firstElementChild!;
    expect(tile.className).toMatch(/kpiCompact/);
    expect(screen.getByText("Indexed")).toBeInTheDocument();
    render(<Kpi label="Plain" value={1} />);
    expect(screen.getByText("Plain").parentElement!.className).not.toMatch(/kpiCompact/);
  });
});
