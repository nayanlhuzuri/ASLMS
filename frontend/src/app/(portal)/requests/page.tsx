import type { Metadata } from "next";

import { MyRequests } from "@/components/requests/MyRequests";
import { T } from "@/lib/messages";
import { plainParams } from "@/lib/params";
import { parseMineTab } from "@/lib/requests";

export const metadata: Metadata = { title: T.requests.title };

type SP = Promise<Record<string, string | string[] | undefined>>;

// design general-requests, decision 25: My Requests, its tab (`?tab=open|resolved|all`) and page in the address
export default async function Page({ searchParams }: { searchParams: SP }) {
  const query = plainParams(await searchParams);
  const tab = parseMineTab(query.tab);
  const page = Math.max(1, Number(query.page ?? 1) || 1);
  return <MyRequests tab={tab} page={page} />;
}
