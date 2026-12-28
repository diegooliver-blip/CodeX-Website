import { OrdersAdmin } from "@/components/portal/OrdersAdmin";
import { services } from "@/lib/content";

export const metadata = { title: "Pedidos" };

export default function OrdersPage() {
  return <OrdersAdmin services={services.map((s) => ({ slug: s.slug, title: s.title }))} />;
}
