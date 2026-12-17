import type { Metadata } from "next";

import { CourtOrderView } from "@/components/assistant/CourtOrderView";
import { T } from "@/lib/messages";
import { plainParams } from "@/lib/params";

export const metadata: Metadata = { title: T.assistant.courtRecord };

type SP = Promise<Record<string, string | string[] | undefined>>;

export default async function Page({ params, searchParams }: { params: Promise<{ orderId: string }>; searchParams: SP }) {
  const { orderId } = await params;
  const query = plainParams(await searchParams);
  // design research-index-portal, decision 13: `s` names the cited source whose passage the view shows
  // design similar-and-summaries-portal, decision 18: or `search` / `similar_of`, one anchor at a time (`m` first)
  return (
    <CourtOrderView
      orderId={decodeURIComponent(orderId)}
      messageId={query.m ?? null}
      sourceLabel={query.s ?? null}
      search={query.search ?? null}
      similarOf={query.similar_of ?? null}
    />
  );
}
