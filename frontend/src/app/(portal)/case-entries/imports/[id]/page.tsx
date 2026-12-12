import type { Metadata } from "next";

import { ImportReview } from "@/components/entry/ImportReview";
import { parseRowState } from "@/lib/caseImport";
import { T } from "@/lib/messages";
import { plainParams } from "@/lib/params";

export const metadata: Metadata = { title: T.caseImport.oneTitle };

type SP = Promise<Record<string, string | string[] | undefined>>;

// design manual-case-entry, round 6 (decisions 49 and 55): one case sheet, its row filter (`?state=`) and page
export default async function Page({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: SP }) {
  const { id } = await params;
  const query = plainParams(await searchParams);
  const page = Math.max(1, Number(query.page ?? 1) || 1);
  return <ImportReview id={id} state={parseRowState(query.state)} page={page} />;
}
