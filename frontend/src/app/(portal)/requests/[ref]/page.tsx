import { RequestPage } from "@/components/requests/RequestPage";

// design general-requests, decision 25: one request's page; the alert e-mails write the reference's `/` as `-`, which
// the API resolves
export default async function Page({ params }: { params: Promise<{ ref: string }> }) {
  const { ref } = await params;
  return <RequestPage requestRef={decodeURIComponent(ref)} />;
}
