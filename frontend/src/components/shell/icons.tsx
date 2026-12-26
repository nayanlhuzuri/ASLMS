/**
 * The navigation's icons (design portal-ui-redesign, decision 22): inline SVG components, stroke 2, 18 px, no icon
 * library. Each is decorative (`aria-hidden`); the entry's label names it.
 */
import type { ReactNode } from "react";

function Svg({ children, size = 18 }: { children: ReactNode; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
}

export function DashboardIcon() {
  return (
    <Svg>
      <rect x="2" y="2" width="6" height="6" rx="1" />
      <rect x="10" y="2" width="6" height="6" rx="1" />
      <rect x="2" y="10" width="6" height="6" rx="1" />
      <rect x="10" y="10" width="6" height="6" rx="1" />
    </Svg>
  );
}

export function InboxIcon() {
  return (
    <Svg>
      <path d="M2 10h4l1 2h4l1-2h4M2 10l2-6h10l2 6v5H2z" />
    </Svg>
  );
}

export function ClaimIcon() {
  return (
    <Svg>
      <path d="M9 2v14M2 9h14" />
    </Svg>
  );
}

export function CauseListIcon() {
  return (
    <Svg>
      <path d="M3 3h12v12H3zM6 7h6M6 10h6M6 13h3" />
    </Svg>
  );
}

export function FilesIcon() {
  return (
    <Svg>
      <path d="M4 2h7l3 3v11H4z" />
    </Svg>
  );
}

export function CalendarIcon() {
  return (
    <Svg>
      <rect x="2" y="3" width="14" height="13" rx="2" />
      <path d="M2 7h14M6 1v4M12 1v4" />
    </Svg>
  );
}

export function BellIcon({ size = 18 }: { size?: number }) {
  return (
    <Svg size={size}>
      <path d="M9 2.5a5 5 0 0 0-5 5v3L2.5 13.5h13L14 10.5v-3a5 5 0 0 0-5-5zM7.3 15.5a1.9 1.9 0 0 0 3.4 0" />
    </Svg>
  );
}

export function SearchIcon({ size = 18 }: { size?: number }) {
  return (
    <Svg size={size}>
      <circle cx="8" cy="8" r="5" />
      <path d="m12 12 4 4" />
    </Svg>
  );
}

/** A speech bubble: the Case Assistant (the template's icon). */
export function AssistantIcon() {
  return (
    <Svg>
      <path d="M3 3h12v9H8l-4 3v-3H3z" />
      <path d="M6 7h6" />
    </Svg>
  );
}

/** Insights (design state-insights-portal): a pie chart, set apart from the Reports bars. */
export function InsightsIcon() {
  return (
    <Svg>
      <path d="M15 10.5A6 6 0 1 1 7.5 3" />
      <path d="M10 2v6h6a6 6 0 0 0-6-6z" />
    </Svg>
  );
}

export function ReportsIcon() {
  return (
    <Svg>
      <path d="M3 15V9M8 15V5M13 15V7" />
    </Svg>
  );
}

export function AuditIcon() {
  return (
    <Svg>
      <path d="M9 2 3 5v4c0 4 3 6 6 7 3-1 6-3 6-7V5z" />
    </Svg>
  );
}

export function DataIcon() {
  return (
    <Svg>
      <ellipse cx="9" cy="4" rx="6" ry="2" />
      <path d="M3 4v10c0 1.1 2.7 2 6 2s6-.9 6-2V4M3 9c0 1.1 2.7 2 6 2s6-.9 6-2" />
    </Svg>
  );
}

export function SystemIcon() {
  return (
    <Svg>
      <path d="M1 9h3l2-5 3 10 2-6 1.5 3H17" />
    </Svg>
  );
}

/** My Requests (design general-requests, decision 25): a speech bubble with a line of text. */
export function RequestsIcon() {
  return (
    <Svg>
      <path d="M3 3h12v9H8l-4 3v-3H3zM6 7h6" />
    </Svg>
  );
}

export function AdminIcon() {
  return (
    <Svg>
      <circle cx="9" cy="9" r="2.5" />
      <path d="M9 1v3M9 14v3M1 9h3M14 9h3M3.3 3.3l2.1 2.1M12.6 12.6l2.1 2.1M3.3 14.7l2.1-2.1M12.6 5.4l2.1-2.1" />
    </Svg>
  );
}

export function MenuIcon() {
  return (
    <Svg size={20}>
      <path d="M3 5h12M3 9h12M3 13h12" />
    </Svg>
  );
}

export function MoreIcon() {
  return (
    <Svg>
      <circle cx="4" cy="9" r="1" />
      <circle cx="9" cy="9" r="1" />
      <circle cx="14" cy="9" r="1" />
    </Svg>
  );
}

/** The 12 px Pause and Play icons of the sign-in emblem's motion button (design signin-gold-emblem, decision 7). */
export function PauseIcon({ size = 12 }: { size?: number }) {
  return (
    <Svg size={size}>
      <rect x="3" y="2.25" width="4.5" height="13.5" rx="1.5" fill="currentColor" stroke="none" />
      <rect x="10.5" y="2.25" width="4.5" height="13.5" rx="1.5" fill="currentColor" stroke="none" />
    </Svg>
  );
}

export function PlayIcon({ size = 12 }: { size?: number }) {
  return (
    <Svg size={size}>
      <path d="M4.5 2.25v13.5L15.75 9z" fill="currentColor" stroke="none" />
    </Svg>
  );
}

/** The icon of each navigation entry, by its key. */
/** The 16 px chevron of an expanding menu entry (design portal-ui-polish-2, decision 17); it turns 90 degrees open. */
export function ChevronIcon() {
  return (
    <Svg size={16}>
      <path d="M7 4l5 5-5 5" />
    </Svg>
  );
}

export const NAV_ICONS: Record<string, () => ReactNode> = {
  dashboard: DashboardIcon,
  inbox: InboxIcon,
  claim: ClaimIcon,
  causelist: CauseListIcon,
  files: FilesIcon,
  calendar: CalendarIcon,
  alerts: () => <BellIcon />,
  search: () => <SearchIcon />,
  assistant: AssistantIcon,
  requests: RequestsIcon,
  insights: InsightsIcon,
  reports: ReportsIcon,
  audit: AuditIcon,
  data: DataIcon,
  system: SystemIcon,
  admin: AdminIcon,
};
