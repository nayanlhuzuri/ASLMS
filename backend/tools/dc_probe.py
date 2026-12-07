"""District Court (`dc-*`) live probe: the round 1 live check of design `manual-case-entry` (decision 56, backlog row
293 `dc-client-live-check`; owner-approved 5 Dec 2026), first written for row 222 `district-court-live-check`.

A one-off operator tool, not part of the application. Every call goes through the integration layer's District Court
client (`aslms.integration.napix.dc.NapixDistrictCourt` on `NapixClient`: encryption, the shared token, the per-family
rate state) with automatic retries off (`max_attempts=1`, so the call budget is exact), one call at a time. Every
attempt is written by a `NapixRecorder` to `napix_call_log` (each decrypted JSON answer to `napix_responses`) as soon
as it is made, in a session of its own; the run refuses to start when the call log cannot be reached. Since row 224
(`napix-window-per-family`) the District Court rows carry their real `rate_limit_remaining` in their own window; the
NULL one-off of row 222 is gone.

The plan `round1` is decision 56's ten calls plus the one Overview call between two District Court calls of
`napix-window-per-family` decision 2 (owner, 5 Dec 2026), which settles which allowance Overview counts against. The
probe also reads, without a call, both quota windows from the call log before and after the run.

Outputs in `--out`: one decrypted sample per answer with data (`dc_<label>_<tag>.json`, no credentials), and the run
file `dc_probe_run_<UTC time>.json` with each attempt (inputs, HTTP and eCourts status, the decrypted status block of a
failure, the rate headers as sent, the header names only), the windows before and after and the Overview reading. No
credential, token, query string or encrypted request string is printed or written.

Run inside a one-off container of the api image with the court-data switch set on the command line for that run only
(never in a file, never recreating a stack service), mounting this folder read-only at /probe and a scratch folder at
/out:

    python /probe/dc_probe.py --plan round1 --out /out --tag 2026-12-06 --max-calls 11

`--dry-run` prints the plan and makes no call (the switch may stay off). `--only a,b` runs a subset of the plan's
labels and `--spent N` counts N calls already made towards `--max-calls` (to resume after an interruption).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from aslms.core.config import get_settings
from aslms.core.errors import IntegrationError
from aslms.integration.napix.client import NapixClient, NapixResult, nested_list
from aslms.integration.napix.dc import NapixDistrictCourt

OVERVIEW = "overview/overview"
RATE_WORDS = ("ratelimit", "rate-limit", "retry-after", "quota")


@dataclass(frozen=True)
class Step:
    """One call: `method` is a `NapixDistrictCourt` method name (or `overview`), `args` its arguments."""

    label: str
    method: str
    args: tuple[Any, ...] = ()
    why: str = ""
    sample: bool = True  # write the decrypted answer as a sample when it has data


# Decision 56 (manual-case-entry), inputs from the samples of row 222: case types 44 (L A Reference Case) and 46
# (Title Appeal) at ASKM01, CNRs ASKM010024792023 (L A Reference Case 49/2023, filing 780/2023) and ASKM010028022019
# (Title Appeal 24/2019, filing 524/2019); the third CNR of the batch, ASKM010028262019 (Sessions Case 766/2019), is
# from the criminal cause list of court 1 of ASKM01 of 3 Nov 2026. The Overview call sits between calls 2 and 3.
ROUND1: tuple[Step, ...] = (
    Step("casetype_ASKM01", "case_type_master", ("ASKM01",), "1: the case-type master, never called live"),
    Step(
        "case_number_ASKM01_44_49_2023",
        "search_case_number",
        ("ASKM01", 44, 49, 2023),
        "2: expect ASKM010024792023",
    ),
    Step(
        "overview",
        "overview",
        (),
        "11: Overview between two District Court calls (row 224 decision 2)",
        sample=False,  # no District Court sample of the Overview answer (design Deviations, round 1)
    ),
    Step(
        "case_number_ASKM01_46_24_2019",
        "search_case_number",
        ("ASKM01", 46, 24, 2019),
        "3: expect ASKM010028022019",
    ),
    Step(
        "case_number_ASKM01_44_9999999_2023",
        "search_case_number",
        ("ASKM01", 44, 9999999, 2023),
        "4: the no-record form",
    ),
    Step(
        "case_number_ASKM01_0_49_2023",
        "search_case_number",
        ("ASKM01", 0, 49, 2023),
        "5: the input-error form (case type 0)",
    ),
    Step(
        "filing_ASKM01_44_780_2023", "search_filing", ("ASKM01", 44, 780, 2023), "6: expect ASKM010024792023"
    ),
    Step(
        "filing_ASKM01_46_524_2019", "search_filing", ("ASKM01", 46, 524, 2019), "7: expect ASKM010028022019"
    ),
    Step(
        "filing_ASKM01_44_9999999_2023",
        "search_filing",
        ("ASKM01", 44, 9999999, 2023),
        "8: the no-record form",
    ),
    Step(
        "current_status_batch",
        "current_status",
        (["ASKM010024792023", "ASKM010028022019", "ASKM010028262019"],),
        "9: three CNRs in one call (the batch form)",
    ),
    Step("casetype_ASJR06", "case_type_master", ("ASJR06",), "10: Majuli's CJM under Jorhat's prefix"),
)
PLANS: dict[str, tuple[Step, ...]] = {"round1": ROUND1}


class HeaderTap(httpx.AsyncBaseTransport):
    """Wraps the real transport and keeps, per response, the URL path (never the query), the status, the rate headers
    with their values and the names (only) of all other headers."""

    def __init__(self, inner: httpx.AsyncBaseTransport | None = None) -> None:
        self.inner = inner or httpx.AsyncHTTPTransport()
        self.seen: list[dict[str, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self.inner.handle_async_request(request)
        rate = {k: v for k, v in response.headers.items() if any(w in k.lower() for w in RATE_WORDS)}
        self.seen.append(
            {
                "path": request.url.path,
                "status": response.status_code,
                "rate_headers": rate,
                "other_header_names": sorted(k for k in response.headers if k not in rate),
            }
        )
        return response

    async def aclose(self) -> None:
        await self.inner.aclose()


def shape(res: NapixResult | None) -> str:
    if res is None:
        return "-"
    if res.pdf:
        return f"pdf {len(res.pdf)} bytes"
    d = res.data
    if isinstance(d, dict):
        rows = nested_list(d)
        inner = d if rows else next((v for v in d.values() if isinstance(v, dict) and nested_list(v)), None)
        if not rows and inner is not None:
            rows = nested_list(inner)
        top = ", ".join(list(d)[:10])
        return f"keys [{top}]" + (f"; {len(rows)} rows, row keys [{', '.join(rows[0])}]" if rows else "")
    if isinstance(d, list):
        return f"list[{len(d)}]"
    return type(d).__name__


def select_steps(plan: str, only: str | None) -> list[Step]:
    steps = list(PLANS[plan])
    if not only:
        return steps
    wanted = [x.strip() for x in only.split(",") if x.strip()]
    labels = {s.label for s in steps}
    unknown = [w for w in wanted if w not in labels]
    if unknown:
        raise SystemExit(f"unknown step label(s) {unknown}; the plan has {sorted(labels)}")
    return [s for s in steps if s.label in wanted]


async def run_step(dc: NapixDistrictCourt, step: Step) -> NapixResult | None:
    """Makes the step's one call; returns the client's result (also on failure, through `dc.last`)."""
    if step.method == "overview":
        dc.last = None
        dc.last = await dc.client.call(OVERVIEW)
        return dc.last
    await getattr(dc, step.method)(*step.args)
    return dc.last


def overview_reading(facts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Which allowance Overview counted against (row 224 decision 2): the District Court count just before and just
    after the Overview call. A fall of 2 across it means Overview took a District Court call; a fall of 1 means it did
    not. A rise (a window reset in between) settles nothing."""
    idx = next((i for i, f in enumerate(facts) if f["api"] == OVERVIEW), None)
    if idx is None:
        return None
    before = next((f for f in reversed(facts[:idx]) if f["api"].startswith("dc-")), None)
    after = next((f for f in facts[idx + 1 :] if f["api"].startswith("dc-")), None)
    b = before["rate_limit_parsed"][1] if before else None
    a = after["rate_limit_parsed"][1] if after else None
    verdict = "not settled"
    if a is not None and b is not None:
        if b - a == 2:
            verdict = "dc: Overview took one District Court call"
        elif b - a == 1:
            verdict = "not dc: Overview took no District Court call"
        else:
            verdict = f"not settled: the District Court count moved {b - a} across it"
    return {
        "dc_remaining_before": b,
        "overview_remaining": facts[idx]["rate_limit_parsed"][1],
        "dc_remaining_after": a,
        "verdict": verdict,
    }


def windows() -> dict[str, Any]:
    """Read-only: both quota windows as the call log shows them now (no call is made)."""
    from aslms.db.session import session_scope
    from aslms.services import napix_window

    now = datetime.now(UTC)
    settings = get_settings()
    with session_scope() as s:
        return {
            "read_at": now.isoformat(),
            **{f: napix_window.current(s, settings, now, family=f).as_dict(now) for f in ("hc", "dc")},
        }


@dataclass
class Run:
    facts: list[dict[str, Any]] = field(default_factory=list)
    failed: int = 0
    unlogged: bool = False  # a call row could not be written: the run stops before the next call


async def run(args: argparse.Namespace, steps: list[Step]) -> Run:
    from aslms.db.session import get_apart_sessionmaker
    from aslms.services.napix_store import NapixRecorder, require_call_log

    require_call_log("dc_probe")
    started = datetime.now(UTC)
    tap = HeaderTap()
    recorder = NapixRecorder(session_factory=get_apart_sessionmaker())  # no user, no lane: an operator's tool
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    state = Run()
    before = windows()

    def hook(result: NapixResult) -> None:
        last = tap.seen[-1] if tap.seen else None
        if last is not None and not last["path"].endswith(result.api):
            last = None  # no response reached the tap for this attempt (a transport error)
        state.facts.append(
            {
                "api": result.api,
                "params": result.params,
                "called_at": result.called_at.isoformat() if result.called_at else None,
                "ok": result.ok,
                "http_status": result.http_status,
                "napix_status": result.napix_status,
                "error_family": result.error_family,
                "error": (result.error or "")[:300] or None,
                "status_block": None if result.ok else (result.raw_text or "")[:500] or None,
                "duration_ms": result.duration_ms,
                "token_verified": result.token_verified,
                "rate_limit_parsed": list(result.rate_limit),
                "headers": last,
            }
        )
        recorder.on_call(result)
        try:
            recorder.flush_apart(recorder.session_factory)  # written at once, whatever happens next
        except Exception:  # noqa: BLE001 — the client swallows hook errors, so the loop checks the flag
            state.unlogged = True

    spent = args.spent
    try:
        async with NapixClient.from_settings(on_call=hook, transport=tap, max_attempts=1) as client:
            dc = NapixDistrictCourt(client, get_settings().napix_dc_state_code)
            for step in steps:
                if state.unlogged:
                    print(
                        f"[stop] a call row could not be written to napix_call_log; not started: {step.label}"
                    )
                    break
                if spent + len(state.facts) >= args.max_calls:
                    print(f"[stop] --max-calls {args.max_calls} reached; not started: {step.label}")
                    break
                n = len(state.facts)
                res: NapixResult | None = None
                try:
                    res = await run_step(dc, step)
                    status = "ok"
                except IntegrationError as e:
                    state.failed += 1
                    status = f"{type(e).__name__}: {str(e.message)[:200]}"
                saved = "-"
                if step.sample and res is not None and res.ok and res.data is not None and res.pdf is None:
                    p = out / f"dc_{step.label}_{args.tag}.json"
                    p.write_text(
                        json.dumps(res.data, indent=2, ensure_ascii=False, default=str) + "\n",
                        encoding="utf-8",
                        newline="\n",
                    )
                    saved = p.name
                rate = (
                    state.facts[-1]["headers"]["rate_headers"]
                    if len(state.facts) > n and state.facts[-1]["headers"]
                    else {}
                )
                print(f"[{step.label}] {step.why}: {status}; {shape(res)}; saved {saved}; rate {rate}")
    finally:
        after = windows()
        run_file = out / f"dc_probe_run_{started:%Y%m%dT%H%M%SZ}.json"
        run_file.write_text(
            json.dumps(
                {
                    "plan": args.plan,
                    "started_at": started.isoformat(),
                    "steps": [{"label": s.label, "method": s.method, "why": s.why} for s in steps],
                    "attempts": state.facts,
                    "calls_already_spent": spent,
                    "overview": overview_reading(state.facts),
                    "windows_before": before,
                    "windows_after": after,
                    "token_requests_seen": [t for t in tap.seen if "oauth2" in t["path"]],
                },
                indent=2,
                ensure_ascii=False,
                default=str,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"[done] {len(state.facts)} attempts, {state.failed} failed; {run_file.name}")
        print(f"[overview] {json.dumps(overview_reading(state.facts))}")
    return state


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", choices=sorted(PLANS), default="round1")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", required=True, help="sample file suffix, e.g. the date")
    ap.add_argument(
        "--max-calls", type=int, required=True, help="start no new step once N attempts were made"
    )
    ap.add_argument("--spent", type=int, default=0, help="calls already made by an earlier part of the run")
    ap.add_argument("--only", default=None, help="comma-separated step labels of the plan")
    ap.add_argument("--dry-run", action="store_true", help="print the plan; make no call")
    args = ap.parse_args(argv)
    steps = select_steps(args.plan, args.only)
    if args.dry_run:
        for i, s in enumerate(steps, 1):
            print(f"{i:>2}. {s.label}: {s.method}{s.args} ({s.why})")
        print(f"{len(steps)} calls planned; --max-calls {args.max_calls}, --spent {args.spent}")
        return
    if not get_settings().napix_enabled:
        raise SystemExit("the court-data switch is off; set it on the command line for this run only")
    from aslms.services.napix_store import CallLogUnavailable

    try:
        state = asyncio.run(run(args, steps))
    except CallLogUnavailable as e:
        raise SystemExit(str(e)) from None
    # a failure the plan expects (no record, input error) is a finding, not a probe failure: exit 0 when every step ran
    sys.exit(0 if len(state.facts) == len(steps) and not state.unlogged else 1)


if __name__ == "__main__":
    main()
