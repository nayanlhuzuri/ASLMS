"use client";

/**
 * The System Health screen (design api-health-checker; in page tabs since design system-health-tabs), for holders of
 * `admin.service_health`. `SystemFrame` holds the one page header with Check Again, the "court calls switched off"
 * notice and the tab row with each tab's attention mark (decisions 1, 4, 7 and 21); each tab is its own route:
 * - Overview: the headline card (the 24 h answered rate of both families' cards in a ring, the overall sentence and
 *   five figures) and What Needs Attention, one line per other tab (decisions 8 and 9);
 * - High Court APIs: the Access Token card and the 17 cards in four groups, each heading with its count and mark
 *   (decisions 10 to 12);
 * - District Court APIs: the District Court Allowance card and the 11 cards in three groups (decision 13);
 * - ASLMS Services: the checks in their server-defined groups as inner tabs of compact cards (decisions 16 to 18);
 * - Court Calls: unchanged (decision 19).
 * Reading never calls the court. A card opens its family's request console at `?api=<key>&tab=…` on its own tab
 * (decision 5; `useUrlOverlay` with the tab's path), where "Send · 1 Court Call" makes the one call. The marks read
 * every source, so the frame loads the summary, the services, the token and, for Court Calls readers, the e-mail
 * figures on every tab (decision 22); the call log only while its tab is open.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import {
  Badge,
  Button,
  Card,
  Collapsible,
  EmptyState,
  ErrorBanner,
  ItemHead,
  Kpi,
  KvList,
  Loading,
  Notice,
  PageHeader,
  PanelTabs,
  RateRing,
  SparkBars,
  StatusDot,
  Tabs,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { ApiCard, ApiGroup, DataHealth, ServicesHealth, SystemHealth as SystemHealthData } from "@/lib/api/types";
import { formatNumber, formatTime } from "@/lib/format";
import { labelFor } from "@/lib/displayLabels";
import { T } from "@/lib/messages";
import { queryString, type Params } from "@/lib/params";
import { showsCourtCalls, systemRedirect, systemTabsFor, type SystemTab } from "@/lib/routes";
import {
  cardsOf,
  courtTotals,
  dcCardsOf,
  groupDefault,
  mailLate,
  markOf,
  percent,
  ringTone,
  tabLines,
  toneOf,
  typicalMs,
  type Mark,
} from "@/lib/systemHealth";
import { useUrlOverlay } from "@/lib/useUrlOverlay";

import { CONSOLE_TABS, ConsoleModal, type ConsoleTab } from "./Console";
import { CourtCalls, MAIL_KEY, NAPIX_HEALTH_KEY } from "./CourtCalls";
import { DcAllowance } from "./DcAllowance";
import s from "./system.module.css";
import { TOKEN_TABS, TokenCard, TokenModal, useToken, type TokenTab } from "./Token";

export const SUMMARY_KEY = ["system-health"] as const;
export const SERVICES_KEY = ["system-health", "services"] as const;
export const CALLS_KEY = ["system-health", "calls"] as const;
export const SUMMARY_POLL_MS = 60_000;
const TOKEN = "token"; // a reserved key, never a court API

function tabOf<K extends string>(tabs: readonly K[], value: string | undefined): K {
  return (tabs as readonly string[]).includes(value ?? "") ? (value as K) : tabs[0]!;
}

export function useSystemSummary() {
  return useQuery({
    queryKey: SUMMARY_KEY,
    queryFn: () => api<SystemHealthData>("/admin/system-health"),
    refetchInterval: SUMMARY_POLL_MS,
  });
}

export function useServices() {
  return useQuery({
    queryKey: SERVICES_KEY,
    queryFn: () => api<ServicesHealth>("/admin/system-health/services"),
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
}

/** The e-mail figures of Court Calls (`GET /admin/data-health`), read for its tab's mark and Overview's line. */
export function useMail(enabled: boolean) {
  return useQuery({ queryKey: MAIL_KEY, queryFn: () => api<DataHealth>("/admin/data-health"), enabled });
}

// ------------------------------------------------------------------------------------------------ the frame

export function SystemFrame({ children }: { children: ReactNode }) {
  const me = useMe();
  const pathname = usePathname() ?? "/system/overview";
  const qc = useQueryClient();
  const calls = showsCourtCalls(me.data);
  const summary = useSystemSummary();
  const services = useServices();
  const token = useToken();
  const mail = useMail(calls);
  const [checking, setChecking] = useState(false);
  if (me.isPending) return <Loading />;
  const tabs = systemTabsFor(me.data);
  const marks = tabMarks(summary.data, services.data, token.data?.status, calls ? mail.data : null);

  async function checkAgain() {
    setChecking(true);
    try {
      const reads: Promise<unknown>[] = [summary.refetch(), services.refetch(), token.refetch()];
      if (calls) {
        // decision 21: the Court Calls figures on every tab. Shown only on Court Calls, so they are read now when that
        // tab is open and otherwise marked stale, so opening it reads them afresh (design note, Deviations 14).
        reads.push(
          mail.refetch(),
          qc.invalidateQueries({ queryKey: NAPIX_HEALTH_KEY }),
          qc.refetchQueries({ queryKey: CALLS_KEY, type: "active" }),
        );
      }
      await Promise.allSettled(reads);
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="stack">
      <PageHeader
        title={T.system.title}
        subtitle={summary.data ? T.system.subtitle(formatTime(summary.data.as_of)) : undefined}
        primary={
          tabs.length > 0 ? (
            <Button onClick={() => void checkAgain()} busy={checking || summary.isFetching || services.isFetching || token.isFetching}>
              {T.system.checkAgain}
            </Button>
          ) : undefined
        }
      />
      {summary.data && !summary.data.napix_enabled ? <Notice tone="warning">{T.system.switchedOff}</Notice> : null}
      {tabs.length > 0 ? (
        <Tabs
          label={T.system.tabsLabel}
          items={tabs.map((t) => ({
            href: t.href,
            label: labelFor(T.system.tabNames, t.key),
            active: pathname === t.href || pathname.startsWith(t.href + "/"),
            mark: marks[t.key] ?? null,
          }))}
        />
      ) : null}
      {tabs.length > 0 ? children : <EmptyState>{T.notFoundText}</EmptyState>}
    </div>
  );
}

/** Each tab's mark (decision 4): High Court from its 17 cards and the token, District Court from its 11 cards, the
 * services from their checks, Court Calls a warning only for a late e-mail; Overview none. */
export function tabMarks(
  data: SystemHealthData | undefined,
  services: ServicesHealth | undefined,
  tokenStatus: string | undefined,
  mail: DataHealth | null | undefined,
): Partial<Record<SystemTab["key"], Mark | null>> {
  return {
    "high-court": data ? markOf([...cardsOf(data).map((c) => c.status), tokenStatus]) : markOf([tokenStatus]),
    "district-court": data ? markOf(dcCardsOf(data).map((c) => c.status)) : null,
    services: services ? markOf(services.services.map((x) => x.status)) : null,
    calls: mail && mailLate(mail.mail.email_oldest_queued_at) ? { tone: "warning", label: T.system.mark.warning } : null,
  };
}

/** `/system`: the old one-page addresses redirect on the client, the hash included (decision 2). */
export function SystemIndex({ params }: { params: Params }) {
  const me = useMe();
  const router = useRouter();
  useEffect(() => {
    if (me.isPending) return;
    const hash = typeof window === "undefined" ? "" : window.location.hash;
    router.replace(systemRedirect(hash, params, me.data));
  }, [me.isPending, me.data, params, router]);
  return <Loading />;
}

// ------------------------------------------------------------------------------------------------ Overview

export function SystemOverview() {
  const me = useMe();
  const calls = showsCourtCalls(me.data);
  const summary = useSystemSummary();
  const services = useServices();
  const token = useToken();
  const mail = useMail(calls);
  if (summary.isPending) return <Loading />;
  if (!summary.data) return <ErrorBanner error={summary.error} onRetry={() => void summary.refetch()} />;
  const lines = tabLines({
    data: summary.data,
    services: services.data?.services ?? null,
    token: token.data ?? null,
    calls: calls && mail.data ? { mailLate: mailLate(mail.data.mail.email_oldest_queued_at) } : null,
  });
  return (
    <div className="stack">
      <Headline data={summary.data} services={services.data} />
      <Card title={T.system.attentionTitle}>
        <ul className={s.lines}>
          {lines.map((line) => (
            <li key={line.key} className={s.line}>
              <Link href={`/system/${line.key}`} className={s.lineName}>
                {T.system.tabNames[line.key]}
              </Link>
              <span className={s.lineText}>
                {line.mark ? (
                  <>
                    <StatusDot tone={line.mark.tone === "danger" ? "down" : "warn"} />
                    <span className="visually-hidden">{`${line.mark.label}: `}</span>
                  </>
                ) : null}
                {line.text}
              </span>
            </li>
          ))}
        </ul>
        <ErrorBanner error={services.error} onRetry={() => void services.refetch()} />
      </Card>
    </div>
  );
}

function Headline({ data, services }: { data: SystemHealthData; services: ServicesHealth | undefined }) {
  // the ring and the first two figures read both families' cards (decision 8)
  const cards = [...cardsOf(data), ...dcCardsOf(data)];
  const totals = courtTotals(cards);
  const typical = typicalMs(cards);
  const overall = services?.overall;
  const n = overall ? (overall.sentence_key === "not_working" ? overall.counts.not_working : overall.counts.attention) : 0;
  const sentence = (T.system.sentence[overall?.sentence_key ?? "not_known"] ?? T.system.sentence.not_known!)(n);
  const hc = data.window;
  const dc = data.dc_window;
  const known = (v: number | null | undefined): v is number => v !== null && v !== undefined;
  return (
    <Card>
      <div className={s.band}>
        <RateRing
          value={totals.rate}
          tone={ringTone(totals.rate)}
          label={totals.rate === null ? T.system.ringNone : T.system.ringLabel(percent(totals.rate))}
        >
          {totals.rate === null ? (
            <span className="muted">{T.system.ringNone}</span>
          ) : (
            <>
              <b className={s.ringValue}>{percent(totals.rate)}</b>
              <span>{T.system.ringWord}</span>
            </>
          )}
        </RateRing>
        <div className={s.bandBody}>
          <p className={s.sentence} aria-live="polite">
            {sentence}
          </p>
          <div className={s.kpis}>
            <Kpi label={T.system.kpi.answered} value={totals.answered} sub={T.system.kpiSub.answered(formatNumber(totals.calls))} />
            <Kpi label={T.system.kpi.median} value={typical} sub={T.system.kpiSub.median} />
            <Kpi
              label={T.system.kpi.left}
              value={hc.remaining ?? null}
              sub={
                !known(hc.remaining)
                  ? T.system.kpiSub.leftUnknown
                  : hc.next_reset_at
                    ? T.system.kpiSub.resets(formatTime(hc.next_reset_at))
                    : undefined
              }
            />
            <Kpi
              label={T.system.kpi.dcLeft}
              value={dc.remaining ?? null}
              sub={
                !known(dc.remaining) ? T.system.dcUnknown : dc.next_reset_at ? T.system.kpiSub.resets(formatTime(dc.next_reset_at)) : undefined
              }
            />
            <Kpi
              label={T.system.kpi.services}
              value={overall ? overall.counts.services_working : null}
              sub={overall ? T.system.kpiSub.services(overall.counts.services_total) : undefined}
              tone={overall && overall.counts.not_working > 0 ? "danger" : undefined}
            />
          </div>
        </div>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ the court tabs

/** The overlay of a court tab (decision 5): the console of a card of this family, or the token modal on High Court. */
function useConsoleOverlay(params: Params, path: string) {
  const overlay = useUrlOverlay("api", params, path, ["tab"]);
  const openKey = params.api ?? null;
  // the tab lives in the address without a new history entry, so Back still closes; a tab chosen in this overlay
  // wins over the address it was opened with
  const [chosen, setChosen] = useState<{ key: string | null; tab: string } | null>(null);
  const tab = chosen && chosen.key === openKey ? chosen.tab : params.tab;
  function open(key: string) {
    overlay.open(key, { tab: key === TOKEN ? TOKEN_TABS[0] : CONSOLE_TABS[0] });
  }
  function selectTab(next: string) {
    setChosen({ key: openKey, tab: next });
    if (typeof window === "undefined" || !openKey) return;
    const state = (window.history.state as Record<string, unknown> | null) ?? {};
    window.history.replaceState(state, "", path + queryString({ ...params, api: openKey, tab: next }));
  }
  return { openKey, tab, open, close: overlay.close, selectTab };
}

export function HighCourtTab({ params }: { params: Params }) {
  const qc = useQueryClient();
  const summary = useSystemSummary();
  const token = useToken();
  const o = useConsoleOverlay(params, "/system/high-court");
  const openCard = cardsOf(summary.data).find((c) => c.key === o.openKey) ?? null;
  return (
    <div className="stack">
      <ErrorBanner error={summary.error} onRetry={() => void summary.refetch()} />
      <TokenCard token={token.data} onOpen={() => o.open(TOKEN)} />
      {summary.isPending ? <Loading /> : null}
      {summary.data ? <CardGroups groups={summary.data.groups} names={T.system.groups} onOpen={o.open} /> : null}
      {summary.data && openCard ? (
        <ConsoleModal
          apiKey={openCard.key}
          card={openCard}
          napixEnabled={summary.data.napix_enabled}
          tab={tabOf<ConsoleTab>(CONSOLE_TABS, o.tab)}
          onTab={o.selectTab}
          onClose={o.close}
          onSent={() => void qc.invalidateQueries({ queryKey: SUMMARY_KEY })}
        />
      ) : null}
      {o.openKey === TOKEN ? <TokenModal tab={tabOf<TokenTab>(TOKEN_TABS, o.tab)} onTab={o.selectTab} onClose={o.close} /> : null}
    </div>
  );
}

export function DistrictCourtTab({ params }: { params: Params }) {
  const qc = useQueryClient();
  const summary = useSystemSummary();
  const o = useConsoleOverlay(params, "/system/district-court");
  const openCard = dcCardsOf(summary.data).find((c) => c.key === o.openKey) ?? null;
  return (
    <div className="stack">
      <ErrorBanner error={summary.error} onRetry={() => void summary.refetch()} />
      {summary.isPending ? <Loading /> : null}
      {summary.data ? <DcAllowance window={summary.data.dc_window} help={T.system.dcAllowanceHelp} /> : null}
      {summary.data ? <CardGroups groups={summary.data.dc_groups} names={T.system.dcGroups} onOpen={o.open} /> : null}
      {summary.data && openCard ? (
        <ConsoleModal
          apiKey={openCard.key}
          card={openCard}
          napixEnabled={summary.data.napix_enabled}
          tab={tabOf<ConsoleTab>(CONSOLE_TABS, o.tab)}
          onTab={o.selectTab}
          onClose={o.close}
          onSent={() => void qc.invalidateQueries({ queryKey: SUMMARY_KEY })}
        />
      ) : null}
    </div>
  );
}

/** A family's groups, each heading with "n of m Working" and the group's mark (decision 10). */
function CardGroups({ groups, names, onOpen }: { groups: ApiGroup[]; names: Record<string, string>; onOpen: (key: string) => void }) {
  return (
    <>
      {groups.map((g) => {
        const mark = markOf(g.cards.map((c) => c.status));
        return (
          <section key={g.key} className="stack" aria-labelledby={`group-${g.key}`}>
            <div className={s.sectionHead}>
              <h2 id={`group-${g.key}`} className={s.groupTitle}>
                {names[g.key] ?? g.label}
              </h2>
              <span className={s.groupCount}>
                {mark ? <StatusDot tone={mark.tone === "danger" ? "down" : "warn"} /> : null}
                {mark ? <span className="visually-hidden">{`${mark.label}: `}</span> : null}
                {T.system.groupCount(g.working, g.total)}
              </span>
            </div>
            <div className={s.grid}>
              {g.cards.map((c) => (
                <CourtCard key={c.key} card={c} onOpen={() => onOpen(c.key)} />
              ))}
            </div>
          </section>
        );
      })}
    </>
  );
}

/** A court API's card: status and history from the call log, no call; clicking it opens the console. */
function CourtCard({ card, onOpen }: { card: ApiCard; onOpen: () => void }) {
  const name = T.system.apis[card.key] ?? card.label;
  const answered = card.hours.reduce((n, h) => n + h.answered, 0);
  const failed = card.hours.reduce((n, h) => n + h.failed, 0);
  return (
    <article
      className={s.card}
      data-status={card.status}
      data-testid={`card-${card.key}`}
      onClick={(e) => {
        if ((e.target as HTMLElement).closest("button")) return;
        onOpen();
      }}
    >
      {/* the title first, the status badge at the top right in full (design portal-ui-kit-fixes, decision 12) */}
      <ItemHead
        title={
          <h3 className={s.cardName}>
            <button type="button" className={s.nameButton} onClick={onOpen} aria-label={T.system.open(name)}>
              {name}
            </button>
          </h3>
        }
        badges={<Badge tone={toneOf(card.status)}>{T.system.status[card.status] ?? card.status_word}</Badge>}
      />
      <p className={s.muted}>
        {card.last_call
          ? T.system.lastCall(formatTime(card.last_call.called_at), formatNumber(card.last_call.duration_ms))
          : T.system.noCall}
      </p>
      <SparkBars buckets={card.hours} label={T.system.bars(answered, failed)} />
      <p className={s.figures}>
        <span>{T.system.rate24(percent(card.h24.rate))}</span>
        <span>{T.system.rate7(percent(card.d7.rate))}</span>
      </p>
      {/* decision 12: the Connection Check is a High Court screen whose calls the gateway counts as District Court */}
      {card.key === "overview" ? <p className={s.muted}>{T.system.overviewDcLine}</p> : null}
    </article>
  );
}

// ------------------------------------------------------------------------------------------------ ASLMS Services

export function ServicesTab({ params }: { params: Params }) {
  const services = useServices();
  const data = services.data;
  const [chosen, setChosen] = useState<string | null>(null);
  const groups = data?.groups ?? [];
  const active = groupDefault(groups, chosen ?? params.group ?? null);

  function select(key: string) {
    setChosen(key);
    if (typeof window === "undefined") return;
    const state = (window.history.state as Record<string, unknown> | null) ?? {};
    window.history.replaceState(state, "", "/system/services" + queryString({ ...params, group: key }));
  }

  return (
    <div className="stack">
      <ErrorBanner error={services.error} onRetry={() => void services.refetch()} />
      {services.isPending ? <Loading /> : null}
      {data && active ? (
        <PanelTabs
          label={T.system.serviceGroupsLabel}
          idPrefix="services"
          active={active}
          onSelect={select}
          tabs={groups.map((g) => ({
            key: g.key,
            label: g.label,
            count: T.system.groupShort(g.working, g.total),
            countLabel: T.system.groupCount(g.working, g.total),
            mark: markOf([g.status]),
          }))}
        >
          <div className={s.grid}>
            {data.services
              .filter((x) => x.group === active)
              .map((x) => (
                <article key={x.key} className={s.serviceCard} data-status={x.status} data-testid={`service-${x.key}`}>
                  <ItemHead
                    title={<h3 className={s.cardName}>{T.system.labels[x.key] ?? x.label}</h3>}
                    badges={<Badge tone={toneOf(x.status)}>{T.system.serviceStatus[x.status]}</Badge>}
                  />
                  <p className={s.muted}>{x.headline}</p>
                  <p className={s.ms}>{`${formatNumber(x.duration_ms)} ${T.system.ms}`}</p>
                  <Collapsible summary={T.system.showDetails}>
                    {x.facts.length > 0 ? <KvList items={x.facts.map((f) => [f.label, f.value])} /> : <p className={s.muted}>{T.system.noFacts}</p>}
                  </Collapsible>
                </article>
              ))}
          </div>
        </PanelTabs>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Court Calls

export function CallsTab() {
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (!showsCourtCalls(me.data)) return <EmptyState>{T.notFoundText}</EmptyState>;
  return <CourtCalls />;
}
