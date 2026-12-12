import type { Metadata } from "next";

import { Imports } from "@/components/entry/Imports";
import { T } from "@/lib/messages";
import { plainParams } from "@/lib/params";

export const metadata: Metadata = { title: T.caseImport.title };

type SP = Promise<Record<string, string | string[] | undefined>>;

// design manual-case-entry, round 6 (decisions 49 and 55): Enter From a Sheet, its page of past sheets in the address
export default async function Page({ searchParams }: { searchParams: SP }) {
  const query = plainParams(await searchParams);
  const page = Math.max(1, Number(query.page ?? 1) || 1);
  return <Imports page={page} />;
}
