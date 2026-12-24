import { Suspense } from "react";
import { Home } from "@/components/home/Home";

export default function Page() {
  return (
    <Suspense>
      <Home />
    </Suspense>
  );
}
