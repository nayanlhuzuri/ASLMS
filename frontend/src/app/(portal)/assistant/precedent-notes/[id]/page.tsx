import type { Metadata } from "next";

import { PrecedentNotePage } from "@/components/precedent/PrecedentNote";
import { T } from "@/lib/messages";
import { plainParams } from "@/lib/params";

// design precedent-notes-portal, decision 2: the browser tab's title is fixed; the issue's words never go in it
export const metadata: Metadata = { title: T.precedent.title };

type SP = Promise<Record<string, string | string[] | undefined>>;

// design precedent-notes-portal, decision 9: one note, the version in the address (`?version=n`)
export default async function Page({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: SP }) {
  const { id } = await params;
  const query = plainParams(await searchParams);
  return <PrecedentNotePage id={decodeURIComponent(id)} version={query.version ?? null} />;
}
