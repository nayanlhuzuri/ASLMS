import { CourtCaseTypes } from "@/components/admin/CourtCaseTypes";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CourtCaseTypes courtId={decodeURIComponent(id)} />;
}
