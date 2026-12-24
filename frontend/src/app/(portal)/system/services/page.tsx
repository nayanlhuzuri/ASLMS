import { ServicesTab } from "@/components/system/SystemHealth";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

export default async function Page({ searchParams }: { searchParams: SP }) {
  return <ServicesTab params={plainParams(await searchParams)} />;
}
