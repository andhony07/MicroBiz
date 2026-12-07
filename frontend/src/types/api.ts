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
    currency: string;
    timezone: string;
    include_demo: boolean;
  };
  daily_series: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  weekly_series: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  monthly_series: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  hourly_distribution: Array<{ hour: number; label: string; revenue: string; count: number }>;
  status_distribution: Array<{ status: string; count: number; amount: string }>;
  day_of_week_activity: Array<{ label: string; revenue: string; transaction_count: number; average_value: string }>;
  previous_period_revenue: string;
  current_period_revenue: string;
  period_growth_pct: string;
}

export interface ReconciliationBatch {
  id: string;
  store_id: string;
  filename: string;
  source_format: string;
  total_rows: number;
  matched_count: number;
  unmatched_credits_count: number;
  outgoing_count: number;
  reversal_count: number;
  duplicate_count: number;
  status: string;
  created_at: string;
}

export interface ReconciliationRecord {
  id: string;
  batch_id: string;
  row_number: number;
  transaction_date: string | null;
  description: string;
  utr_reference: string | null;
  direction: "credit" | "debit";
  amount: string;
  classification: string;
  match_status: string;
  matched_transaction_id: string | null;
  confidence_score: string;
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
  sms_enabled: boolean;
  whatsapp_enabled: boolean;
  max_retries: number;
}

export interface NotificationJob {
  id: string;
  channel: string;
  event_type: string;
  message_body: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  last_error: string | null;
  created_at: string;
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

export interface AuditLogItem {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
  created_at: string;
}
