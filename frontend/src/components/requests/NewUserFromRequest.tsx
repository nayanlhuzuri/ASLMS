"use client";

/*
 * Open New User Form on a New User request (design general-requests, decision 14). The address carries only the
 * request's reference (`/admin/users/new?from_request=<ref>`); the person's details are read here from
 * `GET /requests/{ref}` under the handler's own sign-in, so they never reach the proxy's access log or the browser
 * history (row 292, point 2). The form then comes back to the request, without `?head=`.
 */

import { useQuery } from "@tanstack/react-query";

import { NewUserForm, useDesignations } from "@/components/admin/Users";
import { ErrorBanner, Loading } from "@/components/ui";
import { api } from "@/lib/api/client";
import type { GeneralRequestDetail } from "@/lib/api/types";
import { REQUEST_ERRORS } from "@/lib/messages";
import { apiRequestPath, newUserPrefill, requestPath } from "@/lib/requests";

import { requestKey } from "./RequestPage";

export function NewUserFromRequest({ requestRef }: { requestRef: string }) {
  const designations = useDesignations();
  const query = useQuery({
    queryKey: requestKey(requestRef),
    queryFn: () => api<GeneralRequestDetail>(apiRequestPath(requestRef)),
  });
  const details = (query.data?.details ?? null) as Record<string, unknown> | null;
  const designationId = typeof details?.designation_id === "string" ? details.designation_id : null;

  if (query.isPending || (designationId && designations.isPending)) return <Loading />;
  if (query.error || !query.data) {
    return <ErrorBanner error={query.error} messages={REQUEST_ERRORS} onRetry={() => query.refetch()} />;
  }
  const designationName = designationId ? designations.data?.find((d) => d.id === designationId)?.name : undefined;
  return (
    <NewUserForm
      returnTo={requestPath(query.data.ref_no)}
      withHead={false}
      prefill={query.data.kind === "new_user" ? newUserPrefill(details, designationName) : undefined}
    />
  );
}
