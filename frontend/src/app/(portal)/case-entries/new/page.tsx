import type { Metadata } from "next";

import { EnterCase } from "@/components/entry/EnterCase";
import { T } from "@/lib/messages";
import { plainParams } from "@/lib/params";

export const metadata: Metadata = { title: T.entry.title };

type SP = Promise<Record<string, string | string[] | undefined>>;

// design manual-case-entry, decision 55: Enter a Case; the address carries what Search, a chain suggestion or a
// sheet row already knows (court, CNR, case type, number, year, number kind, number as printed)
export default async function Page({ searchParams }: { searchParams: SP }) {
  return <EnterCase params={plainParams(await searchParams)} />;
}
