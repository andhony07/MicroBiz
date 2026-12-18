export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  last_login_at: string | null;
  role: {
    id: string;
    name: string;
    description: string;
  };
}

export interface Store {
  id: string;
  owner_id: string;
  name: string;
  business_type: string;
  address: string | null;
  phone: string | null;
  gstin: string | null;
  logo_path: string | null;
  timezone: string;
  currency: string;
  demo_mode_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReceivingAccount {
  id: string;
  store_id: string;
  account_label: string;
  account_holder_name: string;
  upi_id: string;
  bank_name: string;
  account_number_last4: string;
  ifsc_code: string;
  merchant_category_code: string | null;
  is_verified: boolean;
  is_primary: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface Transaction {
  id: string;
  store_id: string;
  receiving_account_id: string | null;
  internal_reference: string;
  external_utr: string | null;
  idempotency_key: string | null;
  amount: string;
  currency: string;
  transaction_timestamp: string;
  status: "pending" | "detected" | "confirmed" | "settled" | "failed" | "reversed" | "refunded";
  payment_type: string;
  evidence_source: string;
  provider_reference: string | null;
  customer_reference: string | null;
  reconciliation_status: string;
  is_demo: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface TransactionEvidence {
  id: string;
  transaction_id: string;
  evidence_type: string;
  source_name: string;
  raw_reference: string | null;
  signature_verified: boolean;
  payload_json: Record<string, unknown>;
  recorded_at: string;
}

export interface TransactionDetail extends Transaction {
  evidence_records: TransactionEvidence[];
}

export interface PaginatedTransactions {
  items: Transaction[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface QRConfiguration {
  id: string;
  store_id: string;
  receiving_account_id: string;
  label: string;
  qr_mode: "static" | "fixed_amount";
  fixed_amount: string | null;
  transaction_note: string;
  reference_prefix: string;
  include_logo: boolean;
  brand_color: string;
  upi_uri: string;
  is_active: boolean;
  created_at: string;
}

export interface QRValidation {
  is_valid: boolean;
  upi_uri: string;
  receiving_upi_id: string;
  beneficiary_name: string;
  currency: string;
  amount: string | null;
  merchant_category_code: string | null;
  warnings: string[];
}

export interface AnalyticsOverview {
  kpis: {
    today_confirmed_revenue: string;
    yesterday_confirmed_revenue: string;
    this_week_revenue: string;
    this_month_revenue: string;
    total_confirmed_transactions: number;
    average_transaction_value: string;
    highest_transaction: string;
    lowest_transaction: string;
    pending_verification_amount: string;
    reversed_amount: string;
    refunded_amount: string;
    reversed_count?: number;
    refunded_count?: number;
    unmatched_credits_count?: number;
    unmatched_credits_amount?: string;
    reconciliation_rate_pct?: string;
    currency: string;
    timezone: string;
    include_demo: boolean;
  };
  daily_series: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  weekly_series: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  monthly_series: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  hourly_distribution: Array<{ hour: number; label: string; revenue: string; count: number }>;
  status_distribution: Array<{ status: string; count: number; amount: string }>;
  method_breakdown?: Array<{ method: string; count: number; amount: string }>;
  day_of_week_activity: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  previous_period_revenue: string;
  current_period_revenue: string;
  period_growth_pct: string;
}

export interface CSVPreviewRow {
  row_number: number;
  transaction_date: string | null;
  value_date: string | null;
  description: string;
  utr_reference: string | null;
  direction: "credit" | "debit";
  amount: string;
  balance: string | null;
  classification: string;
}

export interface CSVPreviewResult {
  headers: string[];
  detected_mapping: Record<string, string | null>;
  delimiter?: string;
  opening_balance: string | null;
  closing_balance: string | null;
  balance_consistent?: boolean | null;
  balance_discrepancy?: string | null;
  total_credits?: string;
  total_debits?: string;
  ambiguous_date_rows?: number;
  total_rows: number;
  preview_rows: CSVPreviewRow[];
  errors: Array<{ row_number: number; message: string }>;
}

export interface ReconciliationBatch {
  id: string;
  store_id: string;
  receiving_account_id?: string | null;
  filename: string;
  source_format: string;
  total_rows: number;
  matched_count: number;
  unmatched_credits_count: number;
  outgoing_count: number;
  reversal_count: number;
  duplicate_count: number;
  ambiguous_count?: number;
  error_count?: number;
  opening_balance?: string | null;
  closing_balance?: string | null;
  status: string;
  summary?: Record<string, unknown>;
  created_at: string;
}

export interface ReconciliationRecord {
  id: string;
  batch_id: string;
  row_number: number;
  transaction_date: string | null;
  value_date?: string | null;
  description: string;
  utr_reference: string | null;
  direction: "credit" | "debit";
  amount: string;
  balance?: string | null;
  classification: string;
  match_status: string;
  matched_transaction_id: string | null;
  candidate_transaction_ids?: string[];
  confidence_score: string;
  match_reason?: string | null;
  review_note?: string | null;
  ledger_status?: string;
  ledger_entry_id?: string | null;
  exclusion_reason?: string | null;
  reviewed_at: string | null;
}

export interface PaymentProvider {
  id: string;
  store_id: string;
  provider_code: string;
  display_name: string;
  status: string;
  webhook_url: string | null;
  last_sync_at: string | null;
  config_metadata: Record<string, unknown>;
  configured_keys: string[];
}

export interface NotificationRecipient {
  id: string;
  store_id: string;
  name: string;
  phone_e164: string;
  channel_sms_enabled: boolean;
  channel_whatsapp_enabled: boolean;
  whatsapp_opted_in: boolean;
  is_active: boolean;
}

export interface NotificationPreference {
  id: string;
  store_id: string;
  notify_on_confirmed: boolean;
  notify_on_detected: boolean;
  notify_on_failed_reversal: boolean;
  daily_summary_enabled: boolean;
  daily_summary_hour_ist: number;
  push_enabled: boolean;
  sms_enabled: boolean;
  whatsapp_enabled: boolean;
  max_retries: number;
}

export interface PushSubscriptionItem {
  id: string;
  store_id: string;
  user_id: string;
  endpoint_preview: string;
  device_label: string;
  is_active: boolean;
  last_used_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface NotificationOutboxEventItem {
  id: string;
  store_id: string;
  transaction_id: string;
  event_type: string;
  event_key: string;
  payload_json: Record<string, unknown>;
  status: string;
  dispatch_attempts: number;
  processed_at: string | null;
  acknowledged_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface NotificationJob {
  id: string;
  outbox_event_id?: string | null;
  recipient_id?: string | null;
  push_subscription_id?: string | null;
  channel: string;
  event_type: string;
  message_body: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  delivered_at?: string | null;
  last_error: string | null;
  created_at: string;
  updated_at?: string;
}

export interface ReportItem {
  id: string;
  report_type: string;
  export_format: string;
  date_from: string;
  date_to: string;
  summary_totals: Record<string, unknown>;
  created_at: string;
}

export interface LedgerEntry {
  id: string;
  store_id: string;
  created_by: string;
  entry_type: "income" | "expense";
  payment_method: "cash" | "digital";
  category: string;
  amount: string;
  currency: string;
  entry_date: string;
  description: string;
  counterparty_name: string | null;
  external_reference: string | null;
  source_type: "manual_entry" | "imported_statement" | "system_adjustment";
  status: "recorded" | "pending_review" | "reversed";
  linked_transaction_id: string | null;
  linked_reconciliation_record_id: string | null;
  reversal_reason: string | null;
  reversed_at: string | null;
  reversed_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedLedgerEntries {
  items: LedgerEntry[];
  total: number;
  page: number;
  page_size: number;
}

export interface LedgerCategoryBreakdown {
  category: string;
  amount: string;
  count: number;
}

export interface LedgerSummary {
  total_recorded_income: string;
  total_recorded_expenses: string;
  net_cash_movement: string;
  cash_income: string;
  cash_expenses: string;
  digital_income: string;
  digital_expenses: string;
  expense_by_category: LedgerCategoryBreakdown[];
  income_by_category: LedgerCategoryBreakdown[];
  recorded_count: number;
  pending_review_count: number;
  reversed_count: number;
}

export interface MicroBizTrendPoint {
  label: string;
  income: string;
  expenses: string;
  net_cash_movement: string;
  income_count: number;
  expense_count: number;
}

export interface MicroBizExpenseCategoryPoint {
  category: string;
  amount: string;
  count: number;
  share_pct: string;
}

export interface MicroBizInsight {
  id: string;
  severity: "positive" | "warning" | "info";
  title: string;
  message: string;
  metric_label?: string | null;
  metric_value?: string | null;
}

export interface MicroBizDashboard {
  range_start: string;
  range_end: string;
  kpis: {
    total_recorded_income: string;
    total_recorded_expenses: string;
    net_cash_movement: string;
    cash_income: string;
    digital_income: string;
    cash_expenses: string;
    digital_expenses: string;
    previous_income: string;
    previous_expenses: string;
    previous_net_cash_movement: string;
    income_change_pct: string | null;
    expense_change_pct: string | null;
    awaiting_review_count: number;
  };
  daily_series: MicroBizTrendPoint[];
  weekly_series: MicroBizTrendPoint[];
  monthly_series: MicroBizTrendPoint[];
  expense_by_category: MicroBizExpenseCategoryPoint[];
  payment_method_breakdown: {
    cash_income: string;
    digital_income: string;
    cash_expenses: string;
    digital_expenses: string;
  };
  reconciliation: {
    matched: number;
    unmatched: number;
    awaiting_review: number;
    excluded: number;
    classified_into_ledger: number;
    duplicate_skipped: number;
  };
  insights: MicroBizInsight[];
  cash_closing?: {
    latest_business_date: string | null;
    opening_cash: string | null;
    expected_closing_cash: string | null;
    actual_counted_cash: string | null;
    cash_variance: string | null;
    status: string | null;
  } | null;
  supplier_dues?: {
    total_outstanding_dues: string;
    unpaid_bills_count: number;
    suppliers_with_dues_count: number;
  };
}

export interface ExpenseCategoryItem {
  id: string;
  store_id: string;
  name: string;
  slug: string;
  description: string;
  is_default: boolean;
  is_active: boolean;
  usage_count: number;
  can_delete?: boolean;
  created_at: string;
}

export interface DailyCashPreview {
  business_date: string;
  cash_income: string;
  cash_expenses: string;
  suggested_opening_cash: string;
  already_closed: boolean;
}

export interface DailyCashClosingItem {
  id: string;
  store_id: string;
  business_date: string;
  opening_cash: string;
  cash_income_snapshot: string;
  cash_expenses_snapshot: string;
  expected_closing_cash: string;
  actual_counted_cash: string;
  cash_variance: string;
  status: "closed" | "reopened";
  notes: string | null;
  reopen_reason: string | null;
  closed_at: string;
  reopened_at: string | null;
}

export interface SupplierItem {
  id: string;
  store_id: string;
  name: string;
  phone: string | null;
  email: string | null;
  upi_id: string | null;
  gstin: string | null;
  address: string | null;
  notes: string | null;
  is_active: boolean;
  outstanding_dues: string;
  open_bills_count: number;
  created_at: string;
}

export interface SupplierBillItem {
  id: string;
  store_id: string;
  supplier_id: string;
  supplier_name: string;
  bill_number: string | null;
  bill_date: string;
  due_date: string | null;
  total_amount: string;
  paid_amount: string;
  outstanding_amount: string;
  status: "unpaid" | "partially_paid" | "paid" | "cancelled";
  notes: string | null;
  created_at: string;
}

export interface SupplierPaymentItem {
  id: string;
  store_id: string;
  supplier_id: string;
  supplier_name: string;
  bill_id: string;
  bill_number: string | null;
  ledger_entry_id: string | null;
  payment_date: string;
  payment_method: "cash" | "digital";
  amount: string;
  reference: string | null;
  notes: string | null;
  status: "recorded" | "reversed";
  reversal_reason: string | null;
  reversed_at: string | null;
  created_at: string;
}

export interface AuditLogItem {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
  created_at: string;
}
