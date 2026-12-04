import { NewUserForm } from "@/components/admin/Users";
import { plainParams } from "@/lib/params";

type SP = Promise<Record<string, string | string[] | undefined>>;

// design office-head-picker, decision 8: `?no_office=1` starts No Office Yet ticked, `?return=` is where to go back
// with `?head=<id>` (New Office or the Reactivate dialog)
export default async function Page({ searchParams }: { searchParams: SP }) {
  const query = plainParams(await searchParams);
  // design general-requests, decision 14: Open New User Form on a New User request fills what the request holds and
  // comes back to the request (`from=request`, no `?head=`)
  const fromRequest = query.from === "request";
  return (
    <NewUserForm
      noOffice={query.no_office === "1"}
      returnTo={query.return}
      withHead={!fromRequest}
      prefill={
        fromRequest
          ? { email: query.email, fullName: query.full_name, mobile: query.mobile, office: query.office, designation: query.designation }
          : undefined
      }
    />
  );
}
