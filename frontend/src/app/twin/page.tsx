 "use client";

import { TwinWorkspace } from "@/components/twin/TwinWorkspace";
import { site } from "@/services/api";

export default function TwinPage() {
  return <TwinWorkspace key={site} siteId={site} />;
}
