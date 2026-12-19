# Design: Home page and API reference follow-ups (the Assistant picture's label and first frame, `before_gate`, the court-call test)

```
slug: home-and-api-reference-followups
status: approved
author: architect
date: 2026-12-18
approved_by: owner on 2026-12-18 (as written)
```

## Context
One small cycle for two backlog rows, in the way rows 268 and 271 were folded into row 315. The build order in
`CLAUDE.md` names rows 282 and 289 together, after rows 284 and 285; both of those are now deployed. Both rows are
folded into this one (row 323).

- **Row 282 `home-page-refinements-followups`** (review advisories of row 281, 26 Nov 2026). There are two points
  about the Case Assistant picture on the home page (`/login`).
- **Row 289 `api-reference-followups`** (review advisories of row 283). There are two points about the API reference
  and its tests.

The designs this builds on are `docs/design/home-page.md` (row 274), `docs/design/home-page-refinements.md` (row 281,
decision 3: the playing conversation, "Under `prefers-reduced-motion: reduce` the finished conversation shows at once
and the button is hidden") and `docs/design/api-reference.md` (row 283, decision 4: the court-call marks). No plan
section governs these details. Nothing here departs from the plan. There is **no behaviour change, no endpoint, no
field, no error code and no migration**.

**The code today (checked on `main` at 275934d, 18 Dec 2026).**
1. **The picture's label.** `T.home.samples.assistantAria` (`frontend/src/lib/messages.ts` 459) reads "… each citing
   the court order or cause list and the page it comes from …". The sample conversation (`components/home/sampleData.ts`
   118 to 148) cites two kinds of source:
   - `Court Order`, "Order of …, page 2" (both answers);
   - `Case Details` (the second answer), which has no page.

   Nothing in the picture is a cause list.
2. **The first frame under reduced motion.**
   - `usePrefersReducedMotion` (`components/ui/motion.ts` 28) is `useSyncExternalStore(subscribe, snapshot, () =>
     false)`, so it is false on the server and during hydration.
   - `useSampleChat` (`components/home/homeChat.ts` 123 to 143) returns `frame: still ? finishedFrame(chat) :
     step.frame`. `SampleAssistant` (`HomeSamples.tsx` 257 to 296) renders the Pause button only when `!chat.still`.
   - So the server HTML of `/login` always holds the blank conversation (frame 0: no message, the ask box's
     placeholder) and the Pause button. Under reduced motion, hydration then re-renders with `still` true: the four
     messages appear and the button goes. That is the flash: the blank picture is painted first, then filled.
   - It is below the first screen (row 281 decision 1), so it shows when the visitor scrolls during load, or on a slow
     device.
   - React raises no hydration error, because the first client render uses the server snapshot. The fault is the
     visible swap, not a mismatch.
3. **The emblem already avoids this.** `GoldEmblem.tsx` renders its Pause button only when not reduced, but
   `components/auth/auth.module.css` 254 to 259 hides `.motionBtn` under `@media (prefers-reduced-motion: reduce)`
   ("the button is hidden before hydration too"), and the turning stops by the global motion tokens. That is the
   precedent this note follows for the Assistant picture.
4. **`before_gate`.**
   - `GET` and `PUT /me/notification-preferences` (`api/apidocs/ops_alerts.py` 84 to 95) are `SIGNED_IN` with the
     default `before_gate=False`.
   - Their routes (`api/routers/alerts.py` 259 to 272) depend on `current_user_pending`, so they are reachable before
     the first-sign-in steps are done.
   - The published text therefore says "Any signed-in login that has finished the first-sign-in steps", and each
     lists a 403 with `password_change_required` and `profile_confirmation_required`, which they never answer.
   - A scan of all **342 operations** on 18 Dec 2026 found:

     | Sign-in dependency | Documented access | `before_gate` | Operations |
     |---|---|---|---|
     | `current_user` | SIGNED_IN | False | 24 |
     | `current_user` | a function | False | 302 |
     | none | PUBLIC | False | 7 |
     | `current_user_pending` only | SIGNED_IN | True | 7 |
     | `current_user_pending` only | SIGNED_IN | **False** | **2** (exactly these two) |
5. **The court-call test.** `test_court_call_marks_match_the_routes_that_reach_napix`
   (`backend/tests/unit/test_openapi_docs.py` 143 to 155) takes as "reaching NAPIX" the routes whose own endpoint
   source holds the text `napix_request(`. Today seven routes do, and the test asserts that the marks equal that set.
   A route that reached the layer through a helper or a service would not be in the set, so it could lack
   `x-aslms-court-call` and the test would still pass.

**Not covered.**
- The emblem's button is still unmounted by JavaScript after hydration under reduced motion. It is already hidden by
  CSS from the first paint, so nothing visible changes, and it stays as it is.
- Other users of `usePrefersReducedMotion` (charts, the passage view, the updating bar, user types) render behind
  sign-in after their data loads on the client. No server HTML of theirs is painted first, so they have no such flash.
- Operations that enqueue work for the worker (the data-load and refresh buttons) are not court calls of the request,
  as today (decision 9).

## Decisions

### A. The home page (row 282)

1. **The label names what the picture cites.** `T.home.samples.assistantAria` becomes:

   > A sample Case Assistant conversation about one case: two questions and two answers, each citing the court order
   > or the case details it comes from, with the order's page. The case is not real.

   This follows the row's wording ("the court order or the case details"). "With the order's page" keeps the fact the
   old label gave without claiming a page for Case Details. It is a sentence, not a label, so it is not in Title Case.
   The wording guards (no "allot", no custody-sense "file", no agency names) hold.
2. **Both pictures are in the HTML, and CSS shows the one the computer asks for.** The Assistant picture's body
   holds two copies of the conversation window:
   - **The still copy** (`data-copy="still"`): the finished conversation, built from `finishedFrame(SAMPLE_CHAT)`, a
     constant that never changes after the first render;
   - **The live copy** (`data-copy="live"`): the playing conversation, from the timeline's current frame, as today.

   `home.module.css`:
   - `.chat[data-copy="still"] { display: none; }` by default;
   - in one `@media (prefers-reduced-motion: reduce)` block, `.chat[data-copy="live"] { display: none; }`,
     `.chat[data-copy="still"] { display: flex; }` and `.playBtn { display: none; }`.

   Neither copy's content depends on the motion preference, so the server HTML, the first client render and every
   later render agree. **There is no hydration mismatch by construction, and nothing is swapped at hydration.** The
   browser paints the right copy from the first frame because the media query is read by CSS, before any script runs.

   Both copies keep `inert` and `aria-hidden="true"` inside the one `role="img"` with its label, as today. The hidden
   copy is `display: none`, so it is out of the layout and the accessibility tree. Both copies take the same `.chat`
   box rules, including the container rules and the 1,024 px row height, so the picture's size is the same either way.

   *Alternatives considered:*
   - **Reading `matchMedia` in the first client render, with `suppressHydrationWarning`.** Rejected: the client's
     first render would differ from the server's. React re-renders the subtree, so the flash stays, and the warning
     only hides the mismatch.
   - **Rendering the picture only after mount.** Rejected: the picture would pop in after hydration and move what is
     below it.
   - **The `Sec-CH-Prefers-Reduced-Motion` client hint read on the server.** Rejected: it is sent only by Chromium,
     only after an `Accept-CH` round trip, and it would make `/login`'s HTML vary by request header.
   - **Starting the loop at its resting frame** (the finished conversation first for everyone, then the fade, then
     the play). Rejected: it is one copy, but it changes the motion the owner approved in row 281 decision 3. Visitors
     with motion on would see the finished conversation for 3.5 s before it plays. The choice made here changes
     nothing for them.
3. **The Pause button is always rendered, and CSS hides it under reduced motion** (decision 2's rule, as the
   emblem's `.motionBtn`). It is no longer unmounted by `still`, so the caption bar does not change at hydration
   either. Under reduced motion it is `display: none`: not shown, not focusable and not announced, which is row 281's
   "the button is hidden".
4. **Reduced motion only stops the timer.** `useSampleChat` keeps reading `usePrefersReducedMotion()`, and only to
   decide `playing` (`!still && !paused && inView`).
   - It returns `{ frame, paused, toggle }`, with `frame` always the timeline's current frame.
   - The `still ? finishedFrame(chat) : …` swap and the `still` field go.
   - Under reduced motion the live copy stays at its first frame, hidden, and no timer runs.
   - If the computer's setting changes while the page is open, CSS swaps the copies and the button at once, and the
     timer starts or stops on the hook's change. The two always agree, because both read the same media query.
   - `finishedFrame` and `chatTimeline` keep their signatures.
5. **The window becomes a component.** `SampleAssistant` renders `ChatWindow({ frame, copy })` twice: the crumb,
   the tabs, the thread and the ask box, as today. `data-frame` stays on each window. The `ref` for the in-view
   observer stays on the picture's body. Nothing else of the home page changes: no text but decision 1, no layout and
   no new route.

### B. The API reference (row 289)

6. **The two operations are documented before the gate.** In `ops_alerts.py`, `GET /me/notification-preferences` and
   `PUT /me/notification-preferences` take `before_gate=True`. In the published reference:
   - both read "Any signed-in login, also before the first-sign-in steps are done.";
   - the `GET` and the `PUT` lose their 403 response, because the gate codes were its only content and neither needs
     a function (`error_table`).

   The routes do not change.
7. **A test keeps `before_gate` equal to the route's sign-in dependency.** `test_before_gate_matches_the_sign_in_dependency`,
   parametrised over every operation, reads the route's dependency tree (`route.dependant`, recursively, by identity
   with `deps.current_user` and `deps.current_user_pending`):
   - `current_user` anywhere in the tree (it is also under every `require` / `require_any`): `before_gate` is False;
   - `current_user_pending` without `current_user`: `before_gate` is True, and the access is `SIGNED_IN`;
   - neither: the access is `PUBLIC` and `before_gate` is False.

   The scan in the Context shows this flags exactly the two operations of decision 6 and nothing else.
8. **The court-call test follows calls into services: a static call-graph walk over the `aslms` package.** The walker
   is in `backend/tests/call_graph.py`, beside the other shared test helpers. It is test code with no runtime part. It
   parses every module of `backend/aslms` once with `ast` and works as follows.
   - **The sink** is the NAPIX client being made: any reference in a function body to
     `aslms.integration.napix.client.NapixClient` (its constructor or `NapixClient.from_settings`). A live court call
     needs a client, and making one is the only way to get one. The walk does not need to know which methods are
     called on it.
   - **Edges.** In a function's body and its parameter defaults (FastAPI's `Depends(...)`), every name or dotted
     name that resolves to a function or class of the package is followed. This covers calls and also callbacks
     passed as arguments (`run_in_threadpool(f)`, `partial(f)`, `Depends(f)`). Resolution covers:
     - the module's own top-level definitions;
     - `from … import … as …` (absolute and relative), followed through re-exports;
     - `import a.b as m`, then `m.f`;
     - `Class.method`;
     - `self.method` inside a class.

     Imports inside function bodies count. Annotations are not edges.
   - **Classes and nested code.** A reference to a class follows all of its methods. A nested function or lambda is
     part of the function it is in.
   - **The boundary.** A function decorated as a Celery task (`@app.task`, `@celery_app.task`, `shared_task`) is not
     followed: what it does runs in the worker, not in the request, so a route that enqueues is not a court call.
     The integration layer itself (`aslms/integration/napix/`) is where the sink is, and it is not walked further.
   - **Starting points.** For each operation, the walk starts from the route's endpoint and every dependency callable
     in `route.dependant`, recursively. A callable defined inside another function (`require.<locals>.check`, the
     `/health` endpoint inside `create_app`) is taken as its outermost enclosing function.
   - **The rewritten test** `test_court_call_marks_match_the_routes_that_reach_napix`:
     1. `reach` is the set of operations whose walk reaches the sink;
     2. the marks equal `reach` minus `NOT_A_COURT_CALL`, a dict of operation to reason, which is **empty** today;
     3. every endpoint and every package dependency of every operation resolves to a definition the walker indexed,
        so no route escapes the walk silently;
     4. `reach` contains every route the old text rule (`napix_request(` in the endpoint source) finds, so the walk is
        never weaker than the rule it replaces;
     5. every `NOT_A_COURT_CALL` entry is still reached and has a reason, so there are no stale exemptions.

     The words, the `napix_busy` 503 and the `x-aslms-court-refusal: outcome` checks stay as they are.

   *Alternatives considered:*
   - **A registry** (a decorator or a list of court-call routes). Rejected: it is self-declared, like the marks it
     would check, so it cannot catch a route that forgets.
   - **A runtime trace** (calling every route with a sink that records). Rejected: it needs a working request and
     fixtures for each of 342 operations, and it finds only the paths the fixtures take.
9. **The walk's limits, stated honestly, and the check that covers them.**
   - **Calls on objects whose type the code does not name are not followed** (`source.fetch()` on a parameter, or
     `getattr`, `importlib` and dispatch tables). This is safe as long as the client is made on the walked path, which
     the sink ensures. The hole is a client made somewhere else and reached dynamically, for example made at start-up
     in `create_app`, kept on `app.state` and used by a route.
   - **The cover is a reviewed list of every function that reaches a client.**
     `test_every_function_reaching_a_napix_client_is_known` walks from every function and method of the package
     outside `aslms/integration/napix/`, with Celery tasks included as starting points, and compares the set that
     reaches the sink with `KNOWN_CLIENT_REACHERS`. Each entry is grouped as route, dependency helper, CLI command or
     worker. On 18 Dec 2026 there are 22:
     - `api.deps.napix_client` and `napix_request`;
     - the seven route endpoints of decision 10;
     - in the CLI: `cli.courts.masters_sync`, `cli.napix_check._client_from_settings`, `napix_check` and `run`,
       `cli.napix_probe._client_from_settings`, `napix_probe_rate` and `run`, and `cli.pipeline.queue_run`,
       `queue_worker` and `sync_masters_cmd`;
     - `services.runner.open_hc`, `run_queue` and `run_queue_once`.

     No Celery task reaches one: the tasks only enqueue. A new function that makes or reaches a client, including a
     client kept on `app.state`, fails the test until it is listed, and its reviewer asks who calls it.
   - **What remains is an existing listed function newly called by a route through a dynamic path.** That is left to
     review. It is named in the test's docstring.
   - **The walk over-approximates.** A class reference follows every method, a reference in a branch that never runs
     counts, and a nested function counts as its parent. A false flag goes into `NOT_A_COURT_CALL` with its reason.
     There are none today.
10. **The routes it newly flags: none.** A prototype of the walk run on `main` at 275934d (all 342 operations; no
    endpoint or dependency left unresolved) reaches the sink from exactly the seven operations already marked, each by
    `deps.napix_request` → `deps.napix_client` → `services.runner.open_hc` → `NapixClient`:
    - `POST /cases/search-court`;
    - `POST /cases/{ref}/fetch-court`;
    - `POST /case-entries/lookup`;
    - `POST /admin/data-load/fetch`;
    - `POST /admin/napix/health/check`;
    - `POST /admin/system-health/napix/{api}/test`;
    - `POST /admin/system-health/token/check`.

    So no `apidocs` court-call mark is added. To check that the walk really follows services, the same prototype with
    `services.audit.write_audit` as the sink reached 170 operations through chains of up to 16 calls. If the built
    walker finds a route the prototype did not, the developer records it under Deviations with what it needs: the
    mark, the court words and the 503 `napix_busy` row, or a `NOT_A_COURT_CALL` reason.
11. **The published reference is regenerated** because of decision 6: `backend/tools/export_openapi.py` (writing
    `frontend/openapi.json`, `docs/api/openapi.json`, `docs/api/ASLMS_API_Reference.html` and
    `docs/ASLMS_API_Reference.docx`), then `npm run gen:api` in `frontend/`, as `docs/api/README.md` says. Only the
    two operations change. The `README`'s list of what the docs test refuses gains "an operation whose `before_gate`
    differs from its sign-in dependency", and its court-call line reads "a court-call mark that does not match the
    routes whose calls reach a NAPIX client".

## Data
No table, column, constraint, index or reference code changes. **No migration.** `docs/schema/schema.md` is
unchanged.

## Services
No service changes. Visibility, audit, NAPIX and AI rules are untouched. The only backend source change is the two
`before_gate=True` arguments in `backend/aslms/api/apidocs/ops_alerts.py`. The rest of part B is tests
(`backend/tests/call_graph.py`, `backend/tests/unit/test_openapi_docs.py`, `backend/tests/unit/test_call_graph.py`) and
the regenerated reference.

## API
No new endpoint, no new field, no new error code, no change in what any route does.

| Endpoint | Function required | Change |
|---|---|---|
| `GET /me/notification-preferences` | none: any signed-in login, before the first-sign-in steps too (`current_user_pending`) | The reference now says so and no longer lists the 403 gate codes (decision 6). Behaviour unchanged. |
| `PUT /me/notification-preferences` | the same | The same; its 422 codes stay. Still audited, as today. |
| The seven court-call operations of decision 10 | as today: `cases.search_court` (search-court, fetch-court), `cases.enter` (lookup), `admin.data_load` (data-load fetch), `admin.napix_refetch` or `admin.masters_sync` (NAPIX health check), `admin.service_health` (Test now, Check token) | None; their marks are now checked by the walk. |

## Frontend
- **`lib/messages.ts`:** `T.home.samples.assistantAria`, as decision 1.
- **`components/home/homeChat.ts`:**
  - `useSampleChat` as decision 4, returning `{ frame, paused, toggle }`;
  - the module comment says reduced motion stops the timer and CSS shows the still copy.
- **`components/home/HomeSamples.tsx`:**
  - `ChatWindow({ frame, copy })`, rendered as the still copy (constant) and the live copy;
  - the Pause / Play button always rendered (decisions 2, 3 and 5).
- **`components/home/home.module.css`:**
  - the default `.chat[data-copy="still"] { display: none; }`;
  - one `@media (prefers-reduced-motion: reduce)` block hiding the live copy and `.playBtn` and showing the still
    copy, placed after the base rules. Its comment names the emblem's `.motionBtn` as the same pattern.
- **The layout signature snapshot** (`components/ui/layout-signature.json`) is regenerated if its test asks, as row 315
  did (deviation 8 there).
- **`frontend/src/lib/api/schema.d.ts`** is regenerated by `npm run gen:api` (decision 11).
- The kit, the shell, the sign-in card and every other route are unchanged.

## Jobs
None.

## Tests

**Backend** (`backend/tests/unit/`, `ruff check .` clean, `pytest -q` green):
- **`test_openapi_docs.py`:**
  - `test_before_gate_matches_the_sign_in_dependency`, parametrised over every operation (decision 7). Run against
    today's `ops_alerts.py`, it fails on exactly the two notification-preference operations.
  - `test_notification_preferences_are_documented_before_the_gate`: both operations' `x-aslms-access` is
    `SIGNED_IN`; their description holds "also before the first-sign-in steps are done"; neither has a 403 response
    and no response lists a gate code.
  - `test_court_call_marks_match_the_routes_that_reach_napix`, rewritten on the walk (decision 8, checks 1 to 5).
  - `test_every_function_reaching_a_napix_client_is_known` (decision 9).
  - `test_published_copy_equals_the_snapshot`, `test_openapi_snapshot.py` and `test_api_reference_outputs.py` green
    after the regeneration.
- **`test_call_graph.py`**, self-tests of the walker on a small package written to `tmp_path` with its own sink. The
  walker:
  - follows a helper in the same module;
  - follows a module-alias call (`svc.f()`) and `from x import f as g`, absolute and relative, through a re-export;
  - follows `self.method` and `Class.method`;
  - follows a class reference to its methods;
  - follows a callback passed as an argument and a `Depends(f)` default;
  - follows an import inside a function body;
  - takes a nested function as part of its parent;
  - stops at a `@app.task` function, including a route that calls `task.delay(...)`;
  - does not count an annotation;
  - does not follow a method call on an untyped parameter. This is the documented limit, asserted so that a change
    to it is deliberate.

  It also answers the chain from start to sink, which the court-call test prints on failure.

**Frontend** (`npm run lint`, `npm run typecheck`, `npm test`, `npm run build` green):
- **`components/home/homeChat.test.tsx`:**
  - the helpers read the live copy (`[data-copy='live']`); every playing test (the order, Pause and Play, the loop,
    holding out of view) is unchanged on it;
  - "under reduced motion", rewritten:
    - the still copy holds question, answer, question, answer with two Sources and the ask box's placeholder;
    - the live copy holds no message and is the same after 5 s of timers (no timer runs);
    - the Pause button is rendered (CSS hides it; the CSS test proves that).
- **A new `components/home/homeSamples.hydration.test.tsx`:**
  - with `matchMedia` answering reduce, `renderToString(<HomeSamples />)` holds the still copy with four messages,
    the live copy blank and the button;
  - `hydrateRoot` over that HTML gives no `onRecoverableError` and no `console.error`;
  - a `MutationObserver` on the picture (child lists, attributes and text, subtree) records **no change** through
    hydration and 5 s of timers. This is the regression of row 282 point 2: against today's code it records the swap;
  - the same with `matchMedia` answering no-preference records changes in the live copy once its first frame's
    400 ms pass, so the observer is proven to see the swap it guards against.

  If the test environment resolves `react-dom/server` to a build that needs `TextEncoder`, the file names the Node
  build. The developer records which.
- **`components/home/home.css.test.ts`:**
  - outside any media block `.chat[data-copy="still"]` is `display: none`;
  - the `@media (prefers-reduced-motion: reduce)` block sets `.chat[data-copy="live"]` and `.playBtn` to
    `display: none` and `.chat[data-copy="still"]` to `display: flex`, and comes after those base rules.
- **The label** (`home.test.tsx`): `T.home.samples.assistantAria` names, in lower case, every source kind the sample
  cites (`court order`, `case details`, read from `SAMPLE_CHAT`) and does not say "cause list". The existing
  `getByRole("img", { name: T.home.samples.assistantAria })` lookups stay.

**Screen check** (`frontend/e2e/uicheck.spec.ts`; the check runs under `reducedMotion: "reduce"` by default and can
switch per state with `page.emulateMedia`, so it can emulate both; 0 findings):
- **`/login (reduced motion, server HTML)`**, at 375, 768, 1,024 and 1,280 px:
  - `init` answers every `/_next/static/**.js` request with an empty script (`route.fulfill`, status 200,
    `application/javascript`, so there is no failed-load console error), so the page is the server HTML with its CSS
    and nothing hydrates;
  - `open` checks, inside `[data-shot='assistant']`:
    - the still copy is visible with four `[data-chat]` and two `[data-chat-sources]`;
    - the live copy is hidden;
    - "Pause the Sample Conversation" is in the page and hidden;
    - "Pause the Emblem's Movement" is hidden (the precedent, now under a check).
- **`/login (motion on, server HTML)`**, at 375 and 1,280 px: `emulateMedia({ reducedMotion: "no-preference" })` and
  the same empty scripts. The live copy is visible with no message, the still copy is hidden, and the Pause button is
  visible.
- **`/login (reduced motion, no change at hydration)`**, at 375 and 1,280 px:
  - `init` adds an init script with a `MutationObserver` on the document (subtree, child lists, attributes, text) that
    counts records whose target is inside `[data-shot='assistant']`;
  - `open` waits until the picture carries React's fiber key (hydration done), waits 1 s more (beyond the first
    frame's 400 ms), then asserts the count is 0 and the still copy is visible.

  Against today's code this state fails.
- The existing `/login` states (motion on, first view, first screen and pictures) stay green. The pictures' tops and
  bottoms stay level at 1,024 and 1,280 px with the still copy shown.
- The uicheck runs on its private network against temporary images, as runbook section 16 says.

## Verification
The deploy is a rebuild of `api` and `web` from a clean worktree of `main`, with no migration:
- `docker compose build api web`;
- `api` and `web` recreated with `--no-deps --force-recreate` and the court-data switch on;
- the web build ID checked against the image's;
- `aslms-backup-1` checked to be up.

The integrator, after the deploy:
1. `/login` answers 200 and `/` 307. The API's health answers 200.
2. **The reference.** Open `docs/api/ASLMS_API_Reference.html` offline. Read My Notification Preferences and Save My
   Notification Preferences: each says "Any signed-in login, also before the first-sign-in steps are done." and lists
   no 403. Find "Court call" and check it shows on the same seven operations as before (decision 10). The Word copy
   shows the same.
3. The test names of decisions 7 to 9 and their passes are recorded in the report, with the walker's count of
   operations walked (342 on 18 Dec 2026) and of reachers (22).

**The owner's browser check** at http://localhost:3000/login:

4. Turn **Animation effects off** in Windows (Settings, Accessibility, Visual effects). Reload `/login` several times,
   scrolling at once to "What You See After Signing In". The Assistant picture shows the whole conversation (two
   questions, two answers with their Sources) from the first paint, with no blank conversation before it and no
   Pause button. The emblem has no Pause button either.
5. Turn **Animation effects on** again and reload. The conversation plays from the start as before, with Pause / Play
   in its caption bar. Pause stops it and Play resumes it.
6. With a screen reader (optional), the picture is read as "… each citing the court order or the case details it comes
   from, with the order's page …".

## Open questions
None. The flash fix keeps the motion approved in row 281 for everyone with motion on (decision 2). The two
`before_gate` operations are a documentation correction. The court-call walk adds no mark today (decision 10).

## Deviations
Written by the developer, 18 Dec 2026.

1. **The hydration state of the screen check starts its watch once the parser has passed the picture.** An observer
   on the whole document from the first byte counts the HTML parser's own insertions of the picture (163 records on the
   first run, with no hydration change at all). The init script now attaches the picture's observer when an element
   after the picture exists (the parser has closed it), and the state also asserts that React had not yet hydrated the
   picture at that moment (`early: false`), so a swap cannot slip in before the watch. Run against a `web` image built
   from `main` at 471b4b0 the state fails with 6 changes at 375 and 1,280 px; against this branch it passes.
2. **`react-dom/server` in the hydration test resolves to the Node build** (`server.node.js`, the build with
   `renderToPipeableStream`) under vitest's jsdom environment; no `TextEncoder` shim is needed. The test file says so.
3. **The walker's small choices.** A class attribute that is not a method (`Client.SOME_CONSTANT`, `self.field`)
   resolves to nothing rather than to the class, so an instance field does not pull in every method of its own class;
   the sink is still reached by the constructor and by `NapixClient.from_settings`. Decorators are not edges, as the
   design's "body and parameter defaults". The walker found exactly the prototype's seven court-call operations and its
   22 reachers. With `services.audit.write_audit` as the sink it reaches 171 operations (the prototype: 170); the
   difference is in the audit check only, which is a sanity check of the walk and adds no mark.
4. **Two extra assertions.** `test_every_function_reaching_a_napix_client_is_known` also asserts that no Celery task is
   among the reachers ("the tasks only enqueue"), and `homeChat.test.tsx` has one more case: with motion on, the still
   copy is present and never changes while the live copy plays.
5. **The layout signature snapshot** (`components/ui/layout-signature.json`) is regenerated for the four new rules of
   `home.module.css` (the still copy's default and the reduced-motion block), as the design allows.
6. **The screen check was run by the developer for the `/login` states only** (`--grep "/login"`: 30 passed and 6
   skipped by their widths across 375, 768, 1,024 and 1,280 px, `findings.json` empty) on a private network against
   temporary images, which were removed afterwards. The full run remains the integrator's.
