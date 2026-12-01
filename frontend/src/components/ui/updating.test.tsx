import { QueryClient, QueryClientProvider, keepPreviousData, useQuery } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isUpdating, Updating, UPDATING_DELAY_MS, UPDATING_MIN_MS } from "./index";

/* The updating state of design filter-loading (decision 1; Tests, "Kit"). */

function stubMotion(reduced: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: query.includes("reduce") ? reduced : false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
}

afterEach(() => {
  vi.useRealTimers();
});

const area = () => screen.getByText("Rows").parentElement!.parentElement!;
const content = () => screen.getByText("Rows").parentElement!;
const bar = () => document.querySelector("[data-updating-bar]");

function Box({ active }: { active: boolean }) {
  return (
    <Updating active={active} className="stack">
      <p>Rows</p>
    </Updating>
  );
}

describe("Updating (design filter-loading, decision 1)", () => {
  it("shows nothing while not updating", () => {
    stubMotion(false);
    render(<Box active={false} />);
    expect(bar()).toBeNull();
    expect(area()).not.toHaveAttribute("aria-busy");
    expect(content()).not.toHaveAttribute("data-stale");
    expect(content()).toHaveClass("stack");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("waits about 150 ms, then shows the bar, dims the content and sets aria-busy", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const { rerender } = render(<Box active={false} />);
    rerender(<Box active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS - 10));
    expect(bar()).toBeNull();
    expect(area()).not.toHaveAttribute("aria-busy");
    act(() => vi.advanceTimersByTime(20));
    expect(bar()).not.toBeNull();
    expect(area()).toHaveAttribute("aria-busy", "true");
    expect(content()).toHaveAttribute("data-stale", "");
    expect(bar()).not.toHaveAttribute("data-still");
  });

  it("a fast answer never shows it", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const { rerender } = render(<Box active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS - 50));
    rerender(<Box active={false} />);
    act(() => vi.advanceTimersByTime(1000));
    expect(bar()).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("once shown it stays about 300 ms, then clears", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const { rerender } = render(<Box active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS));
    expect(bar()).not.toBeNull();
    act(() => vi.advanceTimersByTime(50));
    rerender(<Box active={false} />);
    act(() => vi.advanceTimersByTime(UPDATING_MIN_MS - 100));
    expect(bar()).not.toBeNull();
    act(() => vi.advanceTimersByTime(100));
    expect(bar()).toBeNull();
    expect(area()).not.toHaveAttribute("aria-busy");
    expect(content()).not.toHaveAttribute("data-stale");
  });

  it("a long fetch clears as soon as it ends", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const { rerender } = render(<Box active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS + 2000));
    rerender(<Box active={false} />);
    act(() => vi.advanceTimersByTime(0));
    expect(bar()).toBeNull();
  });

  it("announces Updating… once per update", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const { rerender } = render(<Box active />);
    // the status element at every step: one element, put in once with its words and kept while the update lasts
    const seen: (HTMLElement | null)[] = [];
    const step = (ms: number) => {
      act(() => vi.advanceTimersByTime(ms));
      seen.push(screen.queryByRole("status"));
    };
    step(UPDATING_DELAY_MS);
    for (let i = 0; i < 5; i += 1) {
      rerender(<Box active />);
      step(100);
    }
    const status = seen[0]!;
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveTextContent("Updating…");
    // beside the busy element, never inside it: assistive technology may hold back changes inside a busy region
    expect(area()).toHaveAttribute("aria-busy", "true");
    expect(area().contains(status)).toBe(false);
    expect(status.closest("[aria-busy]")).toBeNull();
    expect(new Set(seen).size).toBe(1);
    rerender(<Box active={false} />);
    step(UPDATING_MIN_MS);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("under reduced motion the bar stands still", () => {
    stubMotion(true);
    vi.useFakeTimers();
    render(<Box active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS));
    expect(bar()).toHaveAttribute("data-still", "");
  });

  it("interactive content is dimmed but stays clickable", () => {
    stubMotion(false);
    vi.useFakeTimers();
    render(
      <Updating active interactive>
        <p>Rows</p>
      </Updating>,
    );
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS));
    expect(content()).toHaveAttribute("data-stale", "interactive");
    expect(content()).not.toHaveAttribute("inert");
  });

  it("stale content is inert, so the keyboard cannot reach the earlier rows either, and not inert once updated", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const { rerender } = render(<Box active={false} />);
    expect(content()).not.toHaveAttribute("inert");
    rerender(<Box active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS));
    expect(content()).toHaveAttribute("inert");
    rerender(<Box active={false} />);
    act(() => vi.advanceTimersByTime(UPDATING_MIN_MS));
    expect(content()).not.toHaveAttribute("inert");
  });

  it("focus inside the content waits on the area while it is inert and goes back when the update ends", () => {
    stubMotion(false);
    vi.useFakeTimers();
    const Paged = ({ active }: { active: boolean }) => (
      <Updating active={active}>
        <p>Rows</p>
        <button>Next Page</button>
      </Updating>
    );
    const { rerender } = render(<Paged active={false} />);
    const next = screen.getByRole("button", { name: "Next Page" });
    next.focus();
    rerender(<Paged active />);
    act(() => vi.advanceTimersByTime(UPDATING_DELAY_MS));
    expect(document.activeElement).toBe(area());
    expect(area()).toHaveAttribute("tabindex", "-1");
    rerender(<Paged active={false} />);
    act(() => vi.advanceTimersByTime(UPDATING_MIN_MS));
    expect(document.activeElement).toBe(next);
    expect(area()).not.toHaveAttribute("tabindex");
  });
});

describe("isUpdating", () => {
  it("is true only while fetching with the earlier key's data", () => {
    expect(isUpdating({ isFetching: true, isPlaceholderData: true })).toBe(true);
    expect(isUpdating({ isFetching: true, isPlaceholderData: false })).toBe(false);
    expect(isUpdating({ isFetching: false, isPlaceholderData: true })).toBe(false);
    expect(isUpdating(undefined, { isFetching: true, isPlaceholderData: true })).toBe(true);
    expect(isUpdating()).toBe(false);
  });
});

describe("driven by React Query", () => {
  function List({ answer }: { answer: (page: number) => Promise<string> }) {
    const [page, setPage] = useState(1);
    const q = useQuery({ queryKey: ["list", page], queryFn: () => answer(page), placeholderData: keepPreviousData, retry: false });
    return (
      <>
        <button onClick={() => setPage((p) => p + 1)}>Next</button>
        {q.error ? <p>Failed</p> : null}
        <Updating active={isUpdating(q)}>
          <p>{q.data ?? "none"}</p>
        </Updating>
      </>
    );
  }

  function client() {
    return new QueryClient({ defaultOptions: { queries: { retry: false } } });
  }

  it("keeps the earlier rows, shows the state, then the new rows; and clears on error", async () => {
    stubMotion(false);
    let release: ((v: string) => void) | null = null;
    let fail: ((e: Error) => void) | null = null;
    const answer = vi.fn((page: number) =>
      page === 1
        ? Promise.resolve("Page 1")
        : new Promise<string>((resolve, reject) => {
            release = resolve;
            fail = reject;
          }),
    );
    render(
      <QueryClientProvider client={client()}>
        <List answer={answer} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Page 1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(bar()).not.toBeNull());
    expect(screen.getByText("Page 1").parentElement).toHaveAttribute("data-stale", "");
    await act(async () => release!("Page 2"));
    expect(await screen.findByText("Page 2")).toBeInTheDocument();
    await waitFor(() => expect(bar()).toBeNull());

    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(bar()).not.toBeNull());
    await act(async () => fail!(new Error("down")));
    expect(await screen.findByText("Failed")).toBeInTheDocument();
    await waitFor(() => expect(bar()).toBeNull());
    expect(document.querySelector("[aria-busy]")).toBeNull();
  });
});
