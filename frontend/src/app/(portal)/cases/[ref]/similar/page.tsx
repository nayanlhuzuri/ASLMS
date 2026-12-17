import { SimilarTab } from "@/components/similar/SimilarTab";

// design similar-and-summaries-portal, decision 11: the Similar Cases tab (under More)
export default async function Page({ params }: { params: Promise<{ ref: string }> }) {
  const { ref } = await params;
  return <SimilarTab caseRef={decodeURIComponent(ref)} />;
}
