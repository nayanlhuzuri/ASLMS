/**
 * The Assistant picture's server HTML and its hydration (design home-and-api-reference-followups, decisions 2 to 4;
 * the regression of row 282 point 2). The server HTML holds both copies of the conversation window, the still copy
 * finished and the live copy at its first frame, and the Pause / Play button; CSS shows the one the computer asks for.
 * Under reduced motion nothing in the picture changes through hydration and 5 s of timers, with no recoverable error
 * and no console error. With motion on, the same observer sees the live copy change once its first frame's 400 ms
 * pass, so it would see a swap. Under vitest's jsdom environment `react-dom/server` resolves to the Node build
 * (`server.node.js`, the one with `renderToPipeableStream`), which needs no `TextEncoder` shim.
 */
import { act } from "react";
import { hydrateRoot, type Root } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { T } from "@/lib/messages";

import { CHAT_TIMING } from "./homeChat";
import { HomeSamples } from "./HomeSamples";

const S = T.home.samples;

function motion(reduced: boolean) {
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

let host: HTMLDivElement;
let root: Root | null = null;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IntersectionObserver", undefined); // the picture plays whenever shown
  host = document.createElement("div");
  document.body.appendChild(host);
});

afterEach(() => {
  act(() => root?.unmount());
  root = null;
  host.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const picture = () => host.querySelector("[data-shot='assistant']") as HTMLElement;
const copy = (name: "still" | "live") => picture().querySelector(`[data-copy='${name}']`) as HTMLElement;
const messages = (el: Element) => [...el.querySelectorAll("[data-chat]")].map((m) => m.getAttribute("data-chat"));

/** Writes the server HTML into the page, watches the picture, hydrates, runs `ms` of timers; the records seen. */
async function hydrateAndWatch(ms: number) {
  const recoverable: unknown[] = [];
  const errors = vi.spyOn(console, "error");
  const seen: MutationRecord[] = [];
  const observer = new MutationObserver((records) => seen.push(...records));
  observer.observe(picture(), { childList: true, attributes: true, characterData: true, subtree: true });
  await act(async () => {
    root = hydrateRoot(host, <HomeSamples />, { onRecoverableError: (e) => recoverable.push(e) });
  });
  for (let t = 0; t < ms; t += 10) {
    act(() => {
      vi.advanceTimersByTime(10);
    });
  }
  seen.push(...observer.takeRecords());
  observer.disconnect();
  return { seen, recoverable, errors: errors.mock.calls };
}

describe("the server HTML holds both copies and the button", () => {
  it("under reduced motion: the still copy with four messages, the live copy blank, the button", () => {
    motion(true);
    host.innerHTML = renderToString(<HomeSamples />);
    expect(messages(copy("still"))).toEqual(["question", "answer", "question", "answer"]);
    expect(copy("still").querySelectorAll("[data-chat-sources]")).toHaveLength(2);
    expect(messages(copy("live"))).toEqual([]);
    expect(copy("live")).toHaveTextContent(T.assistant.questionPlaceholder);
    expect(picture().querySelector(`button[aria-label='${S.pauseLabel}']`)).not.toBeNull();
  });
});

describe("hydration", () => {
  it("under reduced motion changes nothing in the picture, with no recoverable error and no console error", async () => {
    motion(true);
    host.innerHTML = renderToString(<HomeSamples />);
    const before = picture().outerHTML;
    const { seen, recoverable, errors } = await hydrateAndWatch(5_000);
    expect(recoverable).toEqual([]);
    expect(errors).toEqual([]);
    expect(seen).toHaveLength(0);
    expect(picture().outerHTML).toBe(before);
  });

  it("with motion on, the observer sees the live copy change after its first frame, and the still copy never", async () => {
    motion(false);
    host.innerHTML = renderToString(<HomeSamples />);
    const still = copy("still");
    const live = copy("live");
    const { seen, recoverable, errors } = await hydrateAndWatch(CHAT_TIMING.start + CHAT_TIMING.letter * 4);
    expect(recoverable).toEqual([]);
    expect(errors).toEqual([]);
    expect(seen.length).toBeGreaterThan(0);
    expect(seen.some((r) => live.contains(r.target))).toBe(true);
    expect(seen.some((r) => still.contains(r.target))).toBe(false);
  });
});
