import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { nav, resetNav } from "@/test/nav";
import { controlClass } from "@/components/ui/controls";
import { json, renderWithClient } from "@/test/render";
import { consoleOf, detailOf, referenceOf, routes, sendResult, summary, tokenState } from "@/test/systemFixtures";

import { DistrictCourtTab, HighCourtTab as SystemHealth, SystemFrame } from "./SystemHealth";

const BASE = "/admin/system-health";
const RAW = { api: "cnr", source: "send", response_id: "r", fetched_at: "2026-10-21T14:33:00+05:30", last_seen_at: "2026-10-21T14:33:00+05:30", token_verified: true, bytes: 40, payload: { cino: "GAHC010118832025" } };

type View = ReturnType<typeof renderWithClient>;

/** A new address: the server page renders the screen again with the new query (the wrapper keeps the same client). */
function navigate(view: View, ui: ReactElement) {
  view.rerender(ui);
}

function consoleRoutes(extra: Record<string, unknown> = {}, data = summary()) {
  return routes(data, {
    [`GET ${BASE}/napix/cnr/console`]: consoleOf(),
    [`GET ${BASE}/napix/cnr`]: detailOf("cnr"),
    [`GET ${BASE}/napix/cnr/reference`]: referenceOf(),
    [`GET ${BASE}/napix/token/reference`]: referenceOf("token"),
    ...extra,
  });
}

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

beforeEach(() => {
  resetNav("/system/high-court");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the court cards and the console's address", () => {
  it("a card makes no request other than the list, has no Test now, and opens the console at ?api=cnr&tab=request", async () => {
    const api = consoleRoutes();
    const view = renderWithClient(<SystemHealth params={{}} />);
    const card = await screen.findByTestId("card-cnr");
    expect(within(card).queryByRole("button", { name: /Test now/ })).toBeNull();
    fireEvent.click(card);
    expect(nav.push).toHaveBeenCalledWith("/system/high-court?api=cnr&tab=request");
    expect(api.calls.filter((c) => c.method !== "GET")).toHaveLength(0);
    expect(api.calls.some((c) => c.path.includes("/napix/cnr"))).toBe(false);
    navigate(view, <SystemHealth params={{ api: "cnr", tab: "request" }} />);
    expect(await screen.findByRole("dialog", { name: "Case Details by CNR" })).toBeInTheDocument();
    // Back: the address loses ?api= and the console closes
    navigate(view, <SystemHealth params={{}} />);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("closing the console goes back after opening it, and drops the tab with the overlay otherwise", async () => {
    consoleRoutes();
    const view = renderWithClient(<SystemHealth params={{}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Case Details by CNR: Details" }));
    navigate(view, <SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await waitFor(() => expect((window.history.state as Record<string, unknown> | null)?.__aslmsOverlay).toBe("api=cnr"));
    await userEvent.click(within(dialog).getByRole("button", { name: /close/i }));
    expect(nav.back).toHaveBeenCalledTimes(1);
    window.history.replaceState(null, "", window.location.href);
    navigate(view, <SystemHealth params={{ api: "cnr", tab: "docs" }} />);
    await userEvent.click(await screen.findByRole("button", { name: /close/i }));
    expect(nav.replace).toHaveBeenCalledWith("/system/high-court");
  });

  it("the console has four tabs, a shared link opens its tab, and the token card opens ?api=token with three", async () => {
    consoleRoutes();
    const view = renderWithClient(<SystemHealth params={{ api: "cnr", tab: "history" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const tabs = (await within(dialog).findAllByRole("tab")).map((t) => t.textContent);
    expect(tabs).toEqual(["Request", "Response", "History", "Documentation"]);
    expect(within(dialog).getByRole("tab", { name: "History" })).toHaveAttribute("aria-selected", "true");
    expect(await within(dialog).findByRole("table", { name: "The Last 7 Days" })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("tab", { name: "Documentation" }));
    expect(window.location.search).toBe("?api=cnr&tab=docs");
    navigate(view, <SystemHealth params={{}} />);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "Access Token: Details" }));
    expect(nav.push).toHaveBeenCalledWith("/system/high-court?api=token&tab=token");
    navigate(view, <SystemHealth params={{ api: "token", tab: "token" }} />);
    const token = await screen.findByRole("dialog", { name: "Access Token" });
    expect((await within(token).findAllByRole("tab")).map((t) => t.textContent)).toEqual(["Token", "Request", "Documentation"]);
  });
});

describe("the Request tab", () => {
  it("renders the URL, the pre-filled field, the masked envelope and the plain string", async () => {
    consoleRoutes();
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    expect(await within(dialog).findByLabelText("Method and URL")).toHaveTextContent(
      "GET https://delhigw.napix.gov.in/nic/ecourts/hc-cnr-api/CNR",
    );
    const field = within(dialog).getByRole("textbox", { name: "cino" });
    expect(field).toHaveValue("GAHC010277142024");
    expect(field).toHaveAccessibleDescription(/from data ASLMS holds · mandatory/);
    expect(within(dialog).getByLabelText("The Plain String")).toHaveTextContent("cino=GAHC010277142024");
    const envelope = within(dialog).getByRole("table", { name: "Query Parameters (the Envelope)" });
    expect(within(envelope).getByText("AS…")).toBeInTheDocument();
    expect(within(envelope).getByText("encrypted, 44 characters, not shown")).toBeInTheDocument();
    expect(within(dialog).getByText("Bearer ‹access token, not shown›")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("cURL Template")).toHaveTextContent("<ACCESS_TOKEN>");
  });

  it("editing calls the preview once 400 ms after typing stops and updates the plain string; Reset restores", async () => {
    let previews = 0;
    const api = consoleRoutes({
      [`POST ${BASE}/napix/cnr/preview`]: (call: { body: { values: { cino: string } } }) => {
        previews += 1;
        return { ...consoleOf(), plain: `cino=${call.body.values.cino}`, plain_sha256: "b".repeat(64) };
      },
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const field = await within(dialog).findByRole("textbox", { name: "cino" });
    await userEvent.clear(field);
    await userEvent.type(field, "GAHC010118832025");
    expect(previews).toBe(0);
    await waitFor(() => expect(within(dialog).getByLabelText("The Plain String")).toHaveTextContent("cino=GAHC010118832025"));
    expect(previews).toBe(1);
    expect(api.calls.find((c) => c.path.endsWith("/preview"))!.body).toEqual({ values: { cino: "GAHC010118832025" } });
    expect(field).toHaveAccessibleDescription(/edited by you/);
    await userEvent.click(within(dialog).getByRole("button", { name: "Reset to the Sample" }));
    expect(field).toHaveValue("GAHC010277142024");
    expect(within(dialog).getByLabelText("The Plain String")).toHaveTextContent("cino=GAHC010277142024");
  });

  it("an empty name with its hint keeps Send disabled, a 422 shows the field's message and a 429 the wait", async () => {
    const hidden = consoleOf({
      fields: [{ ...consoleOf().fields[0]!, value: "", prefilled: false, source: "empty", hint: "Type a CNR (the held sample belongs to a case you cannot see)" }],
      plain: "cino=‹type a CNR›",
      plain_complete: false,
      request_token: null,
    });
    consoleRoutes({
      [`GET ${BASE}/napix/cnr/console`]: hidden,
      [`POST ${BASE}/napix/cnr/preview`]: json(422, { detail: { code: "invalid_input", message: "x", errors: { cino: "A CNR is 4 letters and 12 digits; one CNR per send" } } }),
      [`POST ${BASE}/napix/cnr/test`]: json(429, { detail: { code: "test_too_soon", message: "too soon", retry_after: 42 } }, { "retry-after": "42" }),
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const field = await within(dialog).findByRole("textbox", { name: "cino" });
    expect(field).toHaveAccessibleDescription(/cannot see/);
    const send = within(dialog).getByRole("button", { name: "Send · 1 Court Call" });
    expect(send).toBeDisabled();
    expect(send).toHaveAccessibleDescription("Type Every Value First");
    await userEvent.type(field, "BAD");
    expect(await within(dialog).findByText("A CNR is 4 letters and 12 digits; one CNR per send")).toBeInTheDocument();
    expect(send).toBeDisabled();
    expect(send).toHaveAccessibleDescription("Correct the Values Marked First");
  });

  it("a 429 on Send shows the wait", async () => {
    consoleRoutes({
      [`POST ${BASE}/napix/cnr/test`]: json(429, { detail: { code: "test_too_soon", message: "too soon", retry_after: 42 } }, { "retry-after": "42" }),
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Send · 1 Court Call" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Next test possible in 42 s.");
  });

  it("Send is disabled with the reason when the switch is off", async () => {
    consoleRoutes({}, summary(false));
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    expect(within(dialog).getByRole("button", { name: "Send · 1 Court Call" })).toBeDisabled();
  });
});

describe("Send and the Response tab", () => {
  it("Send posts once with the form's values and the Response tab opens with the answer", async () => {
    let posts = 0;
    let release: (v: Response) => void = () => {};
    const api = consoleRoutes({
      [`POST ${BASE}/napix/cnr/test`]: () => {
        posts += 1;
        return new Promise<Response>((r) => (release = r));
      },
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    const send = within(dialog).getByRole("button", { name: "Send · 1 Court Call" });
    fireEvent.click(send);
    fireEvent.click(send);
    expect(posts).toBe(1);
    expect(api.calls.find((c) => c.path.endsWith("/test"))!.body).toEqual({ values: { cino: "GAHC010277142024" } });
    expect(within(dialog).getByText("Sending… (up to 30 s)")).toBeInTheDocument();
    await act(async () => release(json(200, sendResult())));
    expect(await within(dialog).findByText("Answered")).toBeInTheDocument();
    expect(within(dialog).getByRole("tab", { name: "Response" })).toHaveAttribute("aria-selected", "true");
    expect(within(dialog).getByText("X-RateLimit-Limit 1000 · X-RateLimit-Remaining 811")).toBeInTheDocument();
    expect(within(dialog).getByText("verified")).toBeInTheDocument();
    expect(within(dialog).getByText("Shown, not saved to cases. Use Search to add a case.")).toBeInTheDocument();
    // paths not in the field inventory: a warning notice
    const notice = within(dialog).getByText("Not in the field inventory — report it").closest("[role='status']")!;
    expect(notice).toHaveAttribute("data-tone", "warning");
    expect(within(notice as HTMLElement).getByText("brand_new_field")).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === "POST" && c.path.endsWith("/test"))).toHaveLength(1);
  });

  it("the full answer is fetched only when expanded (and then audited by the server)", async () => {
    const api = consoleRoutes({
      [`POST ${BASE}/napix/cnr/test`]: sendResult(),
      [`GET ${BASE}/napix/cnr/response`]: RAW,
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Send · 1 Court Call" }));
    const section = await within(dialog).findByRole("button", { name: "Full Answer (JSON)" });
    expect(api.calls.some((c) => c.path.includes("/response"))).toBe(false);
    await userEvent.click(section);
    expect(await within(dialog).findByLabelText("Full Answer (JSON)")).toHaveTextContent('"cino": "GAHC010118832025"');
    const call = api.calls.find((c) => c.path.includes("/response"))!;
    expect(call.path).toBe(`${BASE}/napix/cnr/response?source=send&response_id=0192f000-0000-7000-8000-000000000001`);
  });

  it("without cases.view_all the full answer section says it is shown only to users who can see every case", async () => {
    const api = consoleRoutes({
      [`GET ${BASE}/napix/cnr/console`]: consoleOf({
        full_answer_allowed: false,
        full_answer_note: "The full answer is shown only to users who can see every case",
        last_send: {
          at: "2026-10-21T14:33:00+05:30", by: "person", recorded: true, edited: false, ok: true, answered: true,
          status: "ok", reason: "The court answered", method: "GET",
          url: "https://delhigw.napix.gov.in/nic/ecourts/hc-cnr-api/CNR", plain: "cino=GAHC010277142024",
          params_sha256: "a".repeat(64), http_status: 200, http_meaning: "Everything is normal", napix_status: null,
          napix_meaning: null, error_family: null, duration_ms: 800, attempts: 1, remaining: 800,
          rate_limit: { limit: 1000, remaining: 800 }, window_reset_at: "2026-10-21T14:34:00+05:30",
          token_verified: true, summary: null, structure: null, inventory_diff: null,
          response_id: "0192f000-0000-7000-8000-000000000001", response_available: true, same_plain_as_form: true,
        },
      }),
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "response" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    expect(await within(dialog).findByText("a person")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Full Answer (JSON)" }));
    expect(within(dialog).getByText("The full answer is shown only to users who can see every case")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path.includes("/response"))).toBe(false);
    await userEvent.click(within(dialog).getByRole("tab", { name: "Request" }));
    expect(within(dialog).getByText("The last send used the same plain string: yes")).toBeInTheDocument();
  });

  it("Help opens the specification at the API's page in a new tab", async () => {
    consoleRoutes();
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "docs" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const help = await within(dialog).findByRole("link", { name: "NAPIX Documentation for This API" });
    expect(help).toHaveAttribute("href", "/api/backend/admin/system-health/docs/hc_spec#page=12");
    expect(help).toHaveAttribute("target", "_blank");
    expect(await within(dialog).findByRole("link", { name: "6.1 Search by CNR API (page 12)" })).toHaveAttribute("target", "_blank");
    expect(within(dialog).getByRole("table", { name: "Status Codes" })).toBeInTheDocument();
  });

  it("Send is the modal's only primary and Check Again the page's", async () => {
    consoleRoutes();
    renderWithClient(
      <SystemFrame>
        <SystemHealth params={{ api: "cnr", tab: "request" }} />
      </SystemFrame>,
    );
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    const inModal = dialog.querySelectorAll("button[data-variant='primary']");
    expect(inModal).toHaveLength(1);
    expect(inModal[0]).toHaveTextContent("Send · 1 Court Call");
    const all = [...document.querySelectorAll("button[data-variant='primary']")].filter((b) => !dialog.contains(b));
    expect(all).toHaveLength(1);
    expect(all[0]).toHaveTextContent("Check Again");
    // the line under Send names the allowance it spends (design system-health-tabs, decision 14d)
    expect(within(dialog).getByText("Counts against the High Court allowance")).toBeInTheDocument();
  });

  it("under reduced motion the console closes at once", async () => {
    stubMotion(true);
    consoleRoutes();
    const view = renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    await screen.findByRole("dialog", { name: "Case Details by CNR" });
    navigate(view, <SystemHealth params={{}} />);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector("[data-closing='true']")).toBeNull();
  });
});

describe("the Access token card and modal", () => {
  it("the card reads the token on open without a POST and shows its state in words", async () => {
    const api = consoleRoutes();
    renderWithClient(<SystemHealth params={{}} />);
    const card = await screen.findByTestId("token-card");
    expect(await within(card).findByText("Held · 42 minutes left")).toBeInTheDocument();
    // design portal-ui-kit-fixes, decision 12: the title first, then the badge; no Lead
    const head = card.querySelector("[data-ui='item-head']") as HTMLElement;
    expect(head.querySelector("[data-lead]")).toBeNull();
    expect(head.firstElementChild!.textContent).toBe("Access Token");
    expect(within(head).getByText("Working")).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  it.each([
    [tokenState(true, { status: "warn", shared_store: false, held: false, ttl_seconds: null }), "Needs Attention", "No shared token store — every court call's client obtains its own token"],
    [tokenState(true, { status: "down", held: false, ttl_seconds: null }), "Not Working", "No token held — the next court call obtains one (1 token request)"],
    [tokenState(false, { status: "unknown", held: false, ttl_seconds: null }), "Not Known", "Court calls are switched off on this server"],
    [tokenState(true, { renewing_soon: true, ttl_seconds: 40 }), "Working", "About to be renewed (under 60 s left)"],
  ])("each status reads in words", async (token, word, line) => {
    consoleRoutes({ [`GET ${BASE}/token`]: token });
    renderWithClient(<SystemHealth params={{}} />);
    const card = await screen.findByTestId("token-card");
    expect(await within(card).findByText(line)).toBeInTheDocument();
    expect(card.querySelector("[data-ui='item-head']")!.lastElementChild!.textContent).toBe(word);
  });

  it("the Token tab lists the facts; Check token shows its cost, posts once and shows the outcome", async () => {
    let posts = 0;
    const api = consoleRoutes({
      [`POST ${BASE}/token/check`]: () => {
        posts += 1;
        return { ok: true, http_status: 200, outcome: "obtained", duration_ms: 300, expires_in: 3600, rate_limit: { limit: null, remaining: null }, token: tokenState(true, { check: { allowed: false, reason: "The token was checked a moment ago; the next check is possible in 600 s", next_allowed_at: null } }) };
      },
    });
    renderWithClient(<SystemHealth params={{ api: "token", tab: "token" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Access Token" });
    expect(await within(dialog).findByText("Yes — 14:31, Case Details by CNR, HTTP 200")).toBeInTheDocument();
    expect(within(dialog).getByText("The token value is never shown.")).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === "POST")).toHaveLength(0);
    const check = within(dialog).getByRole("button", { name: "Check Token · 1 Token Request" });
    fireEvent.click(check);
    fireEvent.click(check);
    expect(posts).toBe(1);
    expect(await within(dialog).findByText("Token request: obtained")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Check Token · 1 Token Request" })).toBeDisabled();
    const help = within(dialog).getByRole("link", { name: "NAPIX Documentation for the Access Token" });
    expect(help).toHaveAttribute("href", "/api/backend/admin/system-health/docs/subscriber_manual#page=10");
  });

  it("Check token shows the wait when refused", async () => {
    consoleRoutes({
      [`POST ${BASE}/token/check`]: json(429, { detail: { code: "check_too_soon", message: "x", retry_after: 540 } }, { "retry-after": "540" }),
    });
    renderWithClient(<SystemHealth params={{ api: "token", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Access Token" });
    expect(await within(dialog).findByLabelText("cURL Template")).toHaveTextContent("<CLIENT_KEY>:<CLIENT_SECRET>");
    await userEvent.click(within(dialog).getByRole("button", { name: "Check Token · 1 Token Request" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("The token was checked a moment ago. Next check possible in 9 minutes.");
  });
});

describe("followups-oct: the full answer, a too-large answer and the button sizes", () => {
  const LATEST = {
    at: "2026-10-21T14:33:00+05:30",
    by: "person" as const,
    structure: null,
    inventory_diff: null,
    response_id: "0192f000-0000-7000-8000-000000000002",
    response_available: true,
    response_too_large: false,
  };

  it("each opening of the full answer fetches again", async () => {
    const api = consoleRoutes({
      [`GET ${BASE}/napix/cnr/console`]: consoleOf({ latest_answer: LATEST }),
      [`GET ${BASE}/napix/cnr/response`]: { ...RAW, source: "latest" },
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "response" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const section = await within(dialog).findByRole("button", { name: "Full Answer (JSON)" });
    const fetches = () => api.calls.filter((c) => c.path.includes("/response?source=latest")).length;
    expect(fetches()).toBe(0);
    await userEvent.click(section);
    await within(dialog).findByLabelText("Full Answer (JSON)");
    expect(fetches()).toBe(1);
    await userEvent.click(section); // closed: nothing fetched
    expect(fetches()).toBe(1);
    await userEvent.click(section); // opened again: read again, so audited again
    await waitFor(() => expect(fetches()).toBe(2));
    expect(await within(dialog).findByLabelText("Full Answer (JSON)")).toHaveTextContent('"cino": "GAHC010118832025"');
  });

  it("too-large answer shows the note", async () => {
    consoleRoutes({
      [`GET ${BASE}/napix/cnr/console`]: consoleOf({ latest_answer: { ...LATEST, response_too_large: true } }),
    });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "response" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    expect(await within(dialog).findByText("This answer is too large to outline here.")).toBeInTheDocument();
    expect(within(dialog).queryByRole("region", { name: "The Structure of the Answer" })).toBeNull();
  });

  it("Copy, Download, Help and Try again are md", async () => {
    const api = consoleRoutes({
      [`GET ${BASE}/napix/cnr/console`]: consoleOf({ latest_answer: LATEST }),
      [`GET ${BASE}/napix/cnr/response`]: { ...RAW, source: "latest" },
    });
    const view = renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    let dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    const copies = within(dialog).getAllByRole("button", { name: "Copy" });
    expect(copies.length).toBeGreaterThanOrEqual(3); // method and URL, plain string, cURL
    for (const b of copies) expect(b).toHaveAttribute("data-size", "md");
    expect(within(dialog).getByRole("link", { name: "NAPIX Documentation for This API" }).className).toContain(controlClass);
    await userEvent.click(within(dialog).getByRole("tab", { name: "Response" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Full Answer (JSON)" }));
    await within(dialog).findByLabelText("Full Answer (JSON)");
    for (const name of ["Copy", "Download"]) {
      const toolbar = within(dialog).getAllByRole("button", { name }).at(-1)!;
      expect(toolbar).toHaveAttribute("data-size", "md");
    }
    // the console's error state, in a fresh client (the console above is cached)
    view.unmount();
    routes(summary(), { [`GET ${BASE}/napix/cnr/console`]: json(500, { detail: "boom" }) });
    renderWithClient(<SystemHealth params={{ api: "cnr", tab: "request" }} />);
    dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    expect(await within(dialog).findByRole("button", { name: "Try Again" })).toHaveAttribute("data-size", "md");
    expect(api.calls.length).toBeGreaterThan(0);
  });
});

describe("the District Court console (design system-health-tabs, decision 14)", () => {
  const DC_URL = "https://delhigw.napix.gov.in/nic/ecourts/dc-cnr-api/cnr";
  const HINT = "No District Court case is held yet; type a CNR";

  function dcConsole(extra: Partial<ReturnType<typeof consoleOf>> = {}) {
    return consoleOf({
      api: "dc_cnr",
      label: "Case Details by CNR",
      url: DC_URL,
      plain: "cino=",
      fields: [
        {
          name: "cino",
          value: "",
          prefilled: false,
          source: "empty",
          editable: true,
          mandatory: true,
          required: true,
          format: "16 letters and digits",
          meaning: "The case's CNR.",
          hint: HINT,
        },
      ],
      sample: { available: false, label: null, reason: HINT },
      doc: { doc: "ecourts_spec", page: 14, section: "5.2 Search by CNR API", available: true },
      family: "dc",
      ...extra,
    });
  }

  function dcRoutes(extra: Record<string, unknown> = {}) {
    return routes(summary(), {
      [`GET ${BASE}/napix/dc_cnr/console`]: dcConsole(),
      [`GET ${BASE}/napix/dc_cnr`]: detailOf("dc_cnr"),
      [`GET ${BASE}/napix/dc_cnr/reference`]: { ...referenceOf("dc_cnr"), doc: { doc: "ecourts_spec", page: 14, section: "5.2 Search by CNR API", available: true } },
      [`POST ${BASE}/napix/dc_cnr/preview`]: (call: { body: { values: { cino: string } } }) => ({
        ...dcConsole(),
        plain: `cino=${call.body.values.cino}`,
      }),
      ...extra,
    });
  }

  beforeEach(() => {
    resetNav("/system/district-court");
  });

  it("a District Court card opens its console on the District Court tab, with Send and the District Court allowance", async () => {
    dcRoutes();
    const view = renderWithClient(<DistrictCourtTab params={{}} />);
    fireEvent.click(await screen.findByTestId("card-dc_cnr"));
    expect(nav.push).toHaveBeenCalledWith("/system/district-court?api=dc_cnr&tab=request");
    navigate(view, <DistrictCourtTab params={{ api: "dc_cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    expect(within(dialog).getByRole("button", { name: "Send · 1 Court Call" })).toBeInTheDocument();
    expect(within(dialog).getByText("Counts against the District Court allowance")).toBeInTheDocument();
    expect(await within(dialog).findByLabelText("Method and URL")).toHaveTextContent(`GET ${DC_URL}`);
  });

  it("an empty field shows its hint, and Send is possible once every value is typed", async () => {
    dcRoutes();
    renderWithClient(<DistrictCourtTab params={{ api: "dc_cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const field = await within(dialog).findByRole("textbox", { name: "cino" });
    expect(field).toHaveAccessibleDescription(new RegExp(HINT));
    const send = within(dialog).getByRole("button", { name: "Send · 1 Court Call" });
    expect(send).toBeDisabled();
    await userEvent.type(field, "ASKM010000492023");
    await waitFor(() => expect(send).toBeEnabled());
  });

  it("one Send posts once to /napix/dc_cnr/test, refreshes the summary, and the signature reads as expected", async () => {
    let posts = 0;
    const api = dcRoutes({
      [`GET ${BASE}/napix/dc_cnr/console`]: dcConsole({
        fields: [{ ...dcConsole().fields[0]!, value: "ASKM010000492023", prefilled: true, source: "held", hint: null }],
      }),
      [`POST ${BASE}/napix/dc_cnr/test`]: () => {
        posts += 1;
        return json(200, sendResult({ api: "dc_cnr", token_verified: false }));
      },
    });
    renderWithClient(<DistrictCourtTab params={{ api: "dc_cnr", tab: "request" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await within(dialog).findByRole("textbox", { name: "cino" });
    const reads = () => api.calls.filter((c) => c.path === BASE).length;
    const before = reads();
    fireEvent.click(within(dialog).getByRole("button", { name: "Send · 1 Court Call" }));
    expect(await within(dialog).findByText("Does Not Match (Expected for the District Court APIs)")).toBeInTheDocument();
    expect(posts).toBe(1);
    expect(api.calls.filter((c) => c.method === "POST" && c.path === `${BASE}/napix/dc_cnr/test`)).toHaveLength(1);
    await waitFor(() => expect(reads()).toBeGreaterThan(before));
  });

  it("the Documentation tab opens the eCourts specification at the API's page", async () => {
    dcRoutes();
    renderWithClient(<DistrictCourtTab params={{ api: "dc_cnr", tab: "docs" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    const help = await within(dialog).findByRole("link", { name: "NAPIX Documentation for This API" });
    expect(help).toHaveAttribute("href", "/api/backend/admin/system-health/docs/ecourts_spec#page=14");
  });

  it("closing returns to the District Court tab", async () => {
    dcRoutes();
    renderWithClient(<DistrictCourtTab params={{ api: "dc_cnr", tab: "history" }} />);
    const dialog = await screen.findByRole("dialog", { name: "Case Details by CNR" });
    await userEvent.click(within(dialog).getByRole("button", { name: /close/i }));
    expect(nav.replace).toHaveBeenCalledWith("/system/district-court");
  });
});
