export function formatINR(value: string | number): string {
  const num = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(num)) return "₹0.00";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatISTDateTime(iso: string): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).format(new Date(iso));
}

export function getStatusBadgeClasses(status: string): string {
  switch (status) {
    case "confirmed":
    case "settled":
    case "matched":
    case "manual_reviewed":
    case "sent":
    case "delivered":
    case "dispatched":
    case "active":
    case "recorded":
    case "classified":
    case "upi_matched":
    case "closed":
    case "paid":
      return "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/25";
    case "pending":
    case "detected":
    case "retrying":
    case "delivery_uncertain":
    case "suggested_match":
    case "ambiguous":
    case "unconfigured":
    case "pending_review":
    case "awaiting_review":
    case "reopened":
    case "partially_paid":
    case "unpaid":
      return "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/25";
    case "failed":
    case "reversed":
    case "refunded":
    case "duplicate":
    case "rejected":
    case "error":
      return "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/25";
    default:
      return "bg-slate-500/15 text-slate-600 dark:text-slate-400 border-slate-500/25";
  }
}
