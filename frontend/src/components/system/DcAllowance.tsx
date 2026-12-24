/**
 * System Health's District Court Allowance card (design napix-window-per-family, decision 9): the District Court APIs
 * have an hourly allowance of their own, so their window is shown apart from the High Court figures. Calls left and the
 * next reset (or Not Known Yet), the calls since the last reset and its recent resets, read from `dc_window` of `GET
 * /admin/system-health`. With no District Court reading in the window's 6-hour lookback it says so. No call is made.
 */
import { Card, DataTable, EmptyState, KvList } from "@/components/ui";
import type { NapixDcWindow } from "@/lib/api/types";
import { formatNumber, formatTime } from "@/lib/format";
import { T } from "@/lib/messages";

export function DcAllowance({ window, help }: { window: NapixDcWindow; help?: string }) {
  const M = T.system;
  // design system-health-tabs, decision 13: the help line names the Connection Check, counted against this allowance
  const helpLine = help ? <p className="muted">{help}</p> : null;
  if (!window.last_reading_at) {
    return (
      <Card title={M.dcTitle}>
        <div className="stack">
          <EmptyState compact>{M.dcNone}</EmptyState>
          {helpLine}
        </div>
      </Card>
    );
  }
  const left = window.remaining === null || window.remaining === undefined ? M.dcUnknown : formatNumber(window.remaining);
  return (
    <Card title={M.dcTitle}>
      <div className="stack">
        <KvList
          items={[
            [M.dcLeft, left],
            [M.dcNextReset, window.next_reset_at ? formatTime(window.next_reset_at) : M.dcUnknown],
            [M.dcSince, window.observed_at ? formatNumber(window.calls) : M.dcUnknown],
          ]}
        />
        {window.recent_resets.length > 0 ? (
          <DataTable
            caption={M.dcResets}
            rows={window.recent_resets}
            rowKey={(r) => r.observed_at}
            columns={[
              { key: "time", header: M.resetCols.time, primary: true, cell: (r) => formatTime(r.observed_at) },
              { key: "before", header: M.resetCols.before, align: "right", cell: (r) => formatNumber(r.previous_remaining) },
              { key: "after", header: M.resetCols.after, align: "right", cell: (r) => formatNumber(r.remaining) },
              { key: "timing", header: M.resetCols.timing, cell: (r) => (r.precise ? M.timing.exact : M.timing.estimated) },
            ]}
          />
        ) : null}
        {helpLine}
      </div>
    </Card>
  );
}
