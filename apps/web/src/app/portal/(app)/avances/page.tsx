import { ProgressAdmin } from "@/components/portal/ProgressAdmin";
import { STAGES } from "@/lib/clientes-api";

export const metadata = { title: "Avances" };

export default function ProgressPage() {
  return <ProgressAdmin stages={STAGES} />;
}
