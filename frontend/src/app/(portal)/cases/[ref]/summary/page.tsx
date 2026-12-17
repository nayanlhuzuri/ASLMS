import { SummaryTab } from "@/components/summaries/SummaryTab";

// design similar-and-summaries-portal, decision 3: the AI Summary tab
export default async function Page({ params }: { params: Promise<{ ref: string }> }) {
  const { ref } = await params;
  return <SummaryTab caseRef={decodeURIComponent(ref)} />;
}
