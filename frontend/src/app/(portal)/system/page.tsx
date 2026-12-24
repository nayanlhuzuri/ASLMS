import { SystemIndex } from "@/components/system/SystemHealth";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

/** `/system`: the old one-page addresses redirect to their tab (design system-health-tabs, decision 2). */
export default async function Page({ searchParams }: { searchParams: SP }) {
  return <SystemIndex params={plainParams(await searchParams)} />;
}
