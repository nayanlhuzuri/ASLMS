import { HighCourtTab } from "@/components/system/SystemHealth";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

export default async function Page({ searchParams }: { searchParams: SP }) {
  return <HighCourtTab params={plainParams(await searchParams)} />;
}
