import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { apiDownloadBlob, apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { ReportItem } from "../../types/api";
import { formatISTDateTime } from "../../utils/format";
import { Button, Card, Input, Select } from "../../components/ui/Primitives";

export function ReportsPage() {
  const { store, includeDemo } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const [reportType, setReportType] = useState("daily");
  const [exportFormat, setExportFormat] = useState<"csv" | "pdf">("pdf");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [downloading, setDownloading] = useState(false);

  const { data: history } = useQuery({
    queryKey: ["reports-history"],
    queryFn: () => apiRequest<ReportItem[]>("/reports"),
    enabled: Boolean(store),
  });

  const handleGenerate = async () => {
    setDownloading(true);
    try {
      const blob = await apiDownloadBlob("/reports/generate", {
        method: "POST",
        body: JSON.stringify({
          report_type: reportType,
          export_format: exportFormat,
          date_from: dateFrom || null,
          date_to: dateTo || null,
          include_demo: includeDemo,
        }),
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `paytrack-${reportType}-report.${exportFormat}`;
      a.click();
      URL.revokeObjectURL(url);
      qc.invalidateQueries({ queryKey: ["reports-history"] });
      notify(`Downloaded ${exportFormat.toUpperCase()} report.`);
    } catch {
      notify("Failed to generate report", "error");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Financial & Operational Reports
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Export formatted CSV and PDF reports with IST timestamps and Indian currency formatting.
        </p>
      </div>

      <Card className="p-6 space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1.5">
            <label className="block text-xs font-medium">Report Type</label>
            <Select value={reportType} onChange={(e) => setReportType(e.target.value)}>
              <option value="daily">Daily Collection Report</option>
              <option value="weekly">Weekly Collection Report</option>
              <option value="monthly">Monthly Collection Report</option>
              <option value="custom">Custom Date-Range Report</option>
              <option value="transaction">Transaction Report</option>
              <option value="reconciliation">Reconciliation Report</option>
              <option value="notification">Notification Delivery Report</option>
              <option value="refund_reversal">Refund & Reversal Report</option>
            </Select>
          </div>
          <div className="space-y-1.5">
            <label className="block text-xs font-medium">Export Format</label>
            <Select
              value={exportFormat}
              onChange={(e) => setExportFormat(e.target.value as "csv" | "pdf")}
            >
              <option value="pdf">PDF Document</option>
              <option value="csv">CSV Spreadsheet</option>
            </Select>
          </div>
          <div className="space-y-1.5">
            <label className="block text-xs font-medium">From Date (optional)</label>
            <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <label className="block text-xs font-medium">To Date (optional)</label>
            <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </div>
        </div>

        <Button onClick={handleGenerate} disabled={downloading}>
          <Download className="h-4 w-4" />
          <span>{downloading ? "Generating..." : "Generate & Download Report"}</span>
        </Button>
      </Card>

      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-sm font-semibold">Recent Report Exports</h3>
        </div>
        <div className="divide-y divide-slate-200 dark:divide-slate-800">
          {history?.map((r) => (
            <div key={r.id} className="flex items-center justify-between px-5 py-3 text-xs">
              <div>
                <span className="font-semibold capitalize">{r.report_type.replace(/_/g, " ")}</span>{" "}
                <span className="uppercase text-slate-500">({r.export_format})</span>
              </div>
              <div className="text-slate-500">{formatISTDateTime(r.created_at)}</div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
