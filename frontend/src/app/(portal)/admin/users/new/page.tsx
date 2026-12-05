import { NewUserForm } from "@/components/admin/Users";
import { NewUserFromRequest } from "@/components/requests/NewUserFromRequest";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

// design office-head-picker, decision 8: `?no_office=1` starts No Office Yet ticked, `?return=` is where to go back
// with `?head=<id>` (New Office or the Reactivate dialog)
export default async function Page({ searchParams }: { searchParams: SP }) {
  const query = plainParams(await searchParams);
  // design general-requests, decision 14: Open New User Form on a New User request carries only the request's
  // reference; the form reads the person's details from the request and comes back to it (row 292, point 2)
  if (query.from_request) return <NewUserFromRequest requestRef={query.from_request} />;
  return <NewUserForm noOffice={query.no_office === "1"} returnTo={query.return} />;
}
