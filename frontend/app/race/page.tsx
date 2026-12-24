import { Suspense } from "react";
import { RacePage } from "@/components/RacePage";
import { Working } from "@/components/ui";

export default function Page() {
  return (
    <Suspense fallback={<Working what="Loading the race" />}>
      <RacePage />
    </Suspense>
  );
}
