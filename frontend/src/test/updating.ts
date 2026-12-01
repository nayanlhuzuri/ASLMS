/**
 * Helpers for the updating state of design filter-loading: an answer the test releases when it chooses, and the bars
 * on screen.
 */
import { act } from "@testing-library/react";

/** A promise with its resolve outside, for an answer that waits until the test releases it. */
export function held<T>(): { promise: Promise<T>; release: (value: T) => Promise<void> } {
  let resolve: (value: T) => void = () => undefined;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return {
    promise,
    release: async (value: T) => {
      await act(async () => resolve(value));
    },
  };
}

/** The updating bars on screen (design filter-loading, decision 1). */
export const updatingBars = () => document.querySelectorAll("[data-updating-bar]");
