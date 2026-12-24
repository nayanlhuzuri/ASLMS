import type { Metadata } from "next";
import type { ReactNode } from "react";

import { SystemFrame } from "@/components/system/SystemHealth";
import { T } from "@/lib/messages";

export const metadata: Metadata = { title: T.system.title };

export default function SystemLayout({ children }: { children: ReactNode }) {
  return <SystemFrame>{children}</SystemFrame>;
}
