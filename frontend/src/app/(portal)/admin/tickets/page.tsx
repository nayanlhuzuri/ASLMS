import { TicketsList } from "@/components/admin/Tickets";
import { plainParams } from "@/lib/params";
import { parseStatus } from "@/lib/tickets";

export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const params = plainParams(await searchParams);
  const chosen = parseStatus(params.status);
  // design list-search, round 3: the search and the sort live in the address beside the status
  return <TicketsList key={chosen} status={chosen} params={params} />;
}
