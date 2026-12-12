import { Courts } from "@/components/admin/Courts";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

export default async function Page({ searchParams }: { searchParams: SP }) {
  return <Courts params={plainParams(await searchParams)} />;
}
