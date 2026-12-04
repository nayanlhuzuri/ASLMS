import { RequestQueue } from "@/components/requests/RequestQueue";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

// design general-requests, decision 25: Administration, General Requests; the tab, filters and page in the address
export default async function Page({ searchParams }: { searchParams: SP }) {
  const query = plainParams(await searchParams);
  return <RequestQueue params={query} />;
}
