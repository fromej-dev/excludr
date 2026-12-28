// Auth types
export interface RegisterData {
  email: string
  name: string
}

/** A code was emailed (the same response whether or not the address has an account). */
export interface CodeSent {
  challenge_id: string
  expires_in: number // seconds
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

// User types
export interface User {
  id: number
  email: string
  name: string
  is_active: boolean
  is_superuser: boolean
  is_verified: boolean
  created_at: string
  updated_at: string
}

// Relevance ranking (prioritized screening)
export interface RankingRun {
  id: number
  created_at: string
  model_version: string
  method: 'model' | 'similarity' | 'random'
  trigger: 'auto' | 'manual'
  triggered_by?: number | null
  labelled_includes: number
  labelled_excludes: number
  scored: number
  duration_ms: number
}

export interface RerankResponse {
  status: 'scheduled' | 'queued'
  last_run: RankingRun | null
}

// Project types
export type StoppingRuleType = 'consecutive' | 'statistical'

export interface Project {
  id: number
  name: string
  description?: string
  review_question?: string
  created_at: string
  updated_at: string
  owner_id: number
  number_of_articles: number
  required_reviewers: number
  prioritized_screening: boolean
  stop_after_consecutive_excludes: number | null
  stopping_rule_type: StoppingRuleType
  /** Fraction 0.80-0.99 (statistical rule). */
  recall_target: number
  /** Significance level 0.001-0.20 (statistical rule). */
  stopping_alpha: number
  ranking_min_random: number
  prioritized_screening_enabled_at: string | null
  stopping_rule_applied_at: string | null
}

export interface ProjectCreate {
  name: string
  description?: string
  review_question?: string
}

export interface ProjectUpdate {
  name?: string
  description?: string
  review_question?: string
  required_reviewers?: 1 | 2
  prioritized_screening?: boolean
  stop_after_consecutive_excludes?: number | null
  stopping_rule_type?: StoppingRuleType
  recall_target?: number
  stopping_alpha?: number
  ranking_min_random?: number
}

// Criteria types
export type CriterionType = 'inclusion' | 'exclusion'

export interface Criterion {
  id: number
  project_id: number
  type: CriterionType
  code: string
  description: string
  rationale?: string
  order: number
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface CriterionCreate {
  type: CriterionType
  code: string
  description: string
  rationale?: string
  order?: number
}

export interface CriterionUpdate {
  type?: CriterionType
  code?: string
  description?: string
  rationale?: string
  order?: number
  is_active?: boolean
}

export interface CriteriaReorder {
  criterion_ids: number[]
}

// Article types
export type ArticleStatus =
  | 'imported'
  | 'screening'
  | 'awaiting_full_text'
  | 'full_text_retrieved'
  | 'included'
  | 'excluded'

export type FinalDecision = 'pending' | 'included' | 'excluded'

export type ScreeningStage = 'title_abstract' | 'full_text' | 'completed'

export interface Article {
  id: number
  project_id: number
  title?: string
  authors: string[]
  abstract?: string
  publication_date?: string
  year?: number
  journal?: string
  doi?: string
  pmid?: string
  keywords: string[]
  full_text_retrieved?: boolean
  full_text_path?: string | null
  full_text_content?: string | null
  /** Where the stored full text came from (unpaywall, pmc, europepmc, upload ...). */
  full_text_source?: string | null
  /** Last automatic retrieval failure, if any. */
  full_text_retrieval_error?: string | null
  /** Sent to full text without title/abstract screening here (screened elsewhere). */
  title_abstract_skipped?: boolean
  relevance_score?: number | null
  not_screened_stopping_rule?: boolean
  status: ArticleStatus
  current_stage: ScreeningStage
  final_decision: FinalDecision
  created_at: string
  updated_at: string
}

/** Columns the articles list can be sorted by (server-side). */
export type ArticleSortField = 'title' | 'year' | 'status' | 'relevance_score'

export type SortOrder = 'asc' | 'desc'

/** Server-side query for the articles list (search, filters, sort, pagination). */
export interface ArticleListOptions {
  status?: ArticleStatus
  final_decision?: FinalDecision
  has_full_text?: boolean
  /** true: only records closed by the stopping rule; false: never those. */
  not_screened_stopping_rule?: boolean
  /** Case-insensitive match on title, authors and journal. */
  search?: string
  sort_by?: ArticleSortField
  order?: SortOrder
  page?: number
  per_page?: number
}

export interface ArticleStats {
  total: number
  by_status: Record<ArticleStatus, number>
  by_decision: Record<FinalDecision, number>
}

// Screening types
export type ScreeningDecisionType = 'include' | 'exclude' | 'uncertain'

export type DecisionSource = 'ai_agent' | 'human'

export interface CriteriaEvaluation {
  criterion_type: string
  met: boolean | null
  confidence: number
  reasoning: string
}

export interface CriterionEvaluation {
  criterion_code: string
  criterion_type: string
  met: boolean | null
  confidence: number
  reasoning: string
}

export interface ScreeningDecision {
  id: number
  article_id: number
  stage: ScreeningStage
  decision: ScreeningDecisionType
  source: DecisionSource
  confidence_score?: number
  reasoning?: string
  primary_exclusion_reason?: string
  criteria_evaluations?: CriterionEvaluation[] | Record<string, CriteriaEvaluation>
  reviewer_id?: number | null
  is_resolution?: boolean
  model_name?: string | null
  criteria_snapshot?: Record<string, number> | null
  created_at: string
}

export interface ScreeningDecisionCreate {
  stage: ScreeningStage
  decision: ScreeningDecisionType
  source: DecisionSource
  confidence_score?: number
  reasoning?: string
  primary_exclusion_reason?: string
  criteria_evaluations?: Record<string, CriteriaEvaluation>
}

/** Article counts from GET /screening/stats (field definitions live in the backend `ScreeningStats`). */
export interface ScreeningStats {
  total_articles: number
  /** Legacy: ≥1 title/abstract decision of any source, AI included. Use title_abstract_completed for progress. */
  screened_title_abstract: number
  /** Legacy: ≥1 full-text decision of any source, AI included. Use full_text_completed for progress. */
  screened_full_text: number
  included: number
  /** Excluded by reviewers at either stage (records closed by the stopping rule are not included). */
  excluded: number
  /** Open articles where a reviewer's current decision at the article's stage is "uncertain". */
  uncertain: number
  /** In title/abstract screening (status `screening`). */
  awaiting_screening: number
  /** Passed title/abstract, still needs a full text. */
  awaiting_full_text: number
  /** Imported but not released for screening yet. */
  imported_not_started: number
  /** Entered title/abstract screening (everything but `imported`). */
  title_abstract_total: number
  /** ≥1 human title/abstract decision (incl. waiting for a second reviewer / in conflict). */
  title_abstract_decided: number
  /** Title/abstract stage settled: advanced to full text or excluded there. */
  title_abstract_completed: number
  excluded_title_abstract: number
  /** Closed at title/abstract by the stopping rule without screening (counted in title_abstract_completed, not in excluded). */
  not_screened_stopping_rule: number
  /** Passed title/abstract (at full text, or included/excluded at full text). */
  full_text_eligible: number
  /** Eligible and past retrieval (= full_text_eligible − awaiting_full_text). */
  full_text_retrieved: number
  /** Has a full text and waits for a full-text decision. */
  awaiting_full_text_screening: number
  /** Eligible with ≥1 human full-text decision. */
  full_text_decided: number
  /** Full-text stage settled (included + excluded_full_text). */
  full_text_completed: number
  excluded_full_text: number
  /** Stopping-rule progress; null unless prioritized screening is on. */
  stopping_rule?: StoppingRuleSummary | null
}

export interface StoppingRuleSummary {
  enabled: boolean
  threshold: number | null
  consecutive_excludes: number
  met: boolean
  applied_at: string | null
  rule_type?: StoppingRuleType
  recall_target?: number
  alpha?: number
  p_value?: number | null
  relevant_found?: number | null
  test_reason?: string | null
}

export type RecallTestReason = 'ok' | 'no_relevant' | 'no_sample' | 'nothing_left'

/** Recall hypothesis test of the statistical stopping rule. */
export interface RecallTest {
  p_value: number | null
  met: boolean
  relevant_found: number
  screened: number
  sample_size: number
  unscreened: number
  min_missed_under_h0: number
  best_sample: number | null
  /** About how many more consecutive excludes would meet the rule. */
  excludes_needed: number | null
  reason: RecallTestReason
}

/** GET /screening/stopping-rule */
export interface StoppingRuleStatus {
  enabled: boolean
  prioritized: boolean
  threshold: number | null
  consecutive_excludes: number
  met: boolean
  rule_type?: StoppingRuleType
  recall_target?: number
  alpha?: number
  statistical?: RecallTest | null
  /** Met and there are records applying would close; show the Apply action only then. */
  can_apply: boolean
  /** Records at title/abstract screening, with or without votes. */
  remaining: number
  /** Of those, without any human title/abstract decision (what applying closes). */
  closable: number
  /** Settled human title/abstract outcomes, all time. */
  screened: number
  /** Records currently closed by the rule. */
  not_screened: number
  last_ranked_at: string | null
  applied_at: string | null
  counting_since: string | null
  last_run: RankingRun | null
}

export interface ApplyStoppingRuleRequest {
  force?: boolean
  /** Required when `force` is true. */
  reason?: string | null
}

export interface ApplyStoppingRuleResult {
  closed: number
  left_open: number
  not_started: number
  screened: number
  threshold: number | null
  consecutive_excludes: number
  rule_type?: StoppingRuleType
  recall_target?: number | null
  alpha?: number | null
  p_value?: number | null
  relevant_found?: number | null
  sample_size?: number | null
  unscreened?: number | null
  forced: boolean
  reason: string | null
  applied_at: string
  counting_since: string | null
  ranking_run_id: number | null
  model_version: string | null
  ranking_method: string | null
}

export interface ReopenNotScreenedResult {
  reopened: number
  previous_applied_at: string | null
}

// Pagination types (fastapi-fsp structure)
export interface PaginationMeta {
  total_items: number
  per_page: number
  current_page: number
  total_pages: number
}

export interface PaginationLinks {
  self: string
  first: string
  next: string | null
  prev: string | null
  last: string
}

export interface PaginatedResponse<T> {
  data: T[]
  meta: {
    pagination: PaginationMeta
    filters?: any[]
    sort?: any
  }
  links: PaginationLinks
}

// Roles and members
export type ProjectRole = 'owner' | 'reviewer' | 'viewer'

export interface ProjectMember {
  user_id: number
  email: string
  name: string
  role: ProjectRole
  created_at: string
}

// Imports
export interface ImportBatch {
  id: number
  project_id: number
  filename: string
  format: string
  records_found: number
  imported: number
  duplicates: number
  title_abstract_screened: boolean
  created_at: string
  created_by: number | null
}

export type ImportKind = 'ris' | 'pubmed'

export interface ImportResult {
  status: string
  message?: string
  articles_created?: number
  articles_updated?: number
  duplicates?: number
  duplicates_by_title_year?: number
  abstracts_fetched?: number
  title_abstract_skipped?: number
}

export interface UploadResponse {
  message: string
  result: ImportResult
}

export interface FullTextUploadResponse {
  message: string
  text_extracted: boolean
  text_length: number
}

// Bulk PDF upload: stage + match, then confirm

export type PdfMatchConfidence = 'high' | 'medium' | 'low'

export interface PdfMatchCandidate {
  article_id: number
  title: string | null
  year: number | null
  first_author: string | null
  has_full_text: boolean
  /** e.g. doi_metadata, doi_filename, doi_text, pmid_filename, title_text, title_filename */
  method: string
  confidence: PdfMatchConfidence
}

/** The article a PDF will be attached to: a match candidate or a search result. */
export interface PdfArticleChoice {
  article_id: number
  title: string | null
  year: number | null
  has_full_text: boolean
}

export interface PdfMatchResult {
  /** Staged upload to confirm or discard; null when the file was rejected. */
  upload_id: string | null
  filename: string
  error: string | null
  text_extracted: boolean
  match: PdfMatchCandidate | null
  candidates: PdfMatchCandidate[]
}

export interface PdfAttachItem {
  upload_id: string
  article_id: number
  replace?: boolean
}

export interface PdfAttachResult {
  upload_id: string
  article_id: number
  status: 'attached' | 'skipped' | 'error'
  detail: string | null
  text_extracted: boolean
}

export interface PdfBulkConfirmResponse {
  attached: number
  results: PdfAttachResult[]
}

// Screening: next article, AI batch, conflicts
export type QueueOrderMode = 'id' | 'random_start' | 'ranked'

export interface NextArticleResponse {
  message?: string
  article: Article | null
  queue_order?: QueueOrderMode
  random_start_remaining?: number
}

export interface StaleAiResponse {
  article_ids: number[]
  count: number
}

export interface RunAiResponse {
  message: string
  article_count: number
  /** Ids actually queued (ineligible, already screened or already queued ids are skipped). */
  article_ids?: number[]
  /** Eligible articles left out because the plan's AI allowance is used up */
  skipped_over_allowance: number
}

export interface AiBatchProgress {
  screened: number
  errors: number
  total: number
}

export interface ReviewerDecision {
  decision_id: number
  reviewer_id: number | null
  reviewer_name: string | null
  decision: ScreeningDecisionType
  reasoning: string | null
  primary_exclusion_reason: string | null
  confidence_score: number | null
  created_at: string | null
}

export interface Conflict {
  article_id: number
  title: string | null
  stage: ScreeningStage
  decisions: ReviewerDecision[]
}

export interface ResolveRequest {
  decision: Exclude<ScreeningDecisionType, 'uncertain'>
  reason: string
  primary_exclusion_reason?: string
}

export interface AiDecisionSummary {
  decision_id: number
  decision: ScreeningDecisionType
  confidence_score: number | null
  reasoning: string | null
}

export interface AiDisagreement {
  article_id: number
  title: string | null
  stage: ScreeningStage
  ai: AiDecisionSummary
  human_decision: ScreeningDecisionType
  human_is_resolution: boolean
}

export interface HumanAgreement {
  reviewers: number[]
  n_articles: number
  percent_agreement: number | null
  cohens_kappa: number | null
}

export interface AiAgreement {
  n_articles: number
  true_positives: number
  false_positives: number
  true_negatives: number
  false_negatives: number
  accuracy: number | null
  sensitivity: number | null
  specificity: number | null
  cohens_kappa: number | null
  ai_uncertain: number
  without_ai_decision: number
}

export interface Agreement {
  stage: ScreeningStage
  required_reviewers: number
  human_vs_human: HumanAgreement | null
  ai_vs_human: AiAgreement
}

// Reporting
export interface PrismaSource {
  filename: string
  format: string
  records_found: number
  imported: number
  duplicates: number
  imported_at: string | null
}

export interface PrismaFlow {
  identification: {
    sources: PrismaSource[]
    records_identified: number
    duplicates_removed: number
    records_after_duplicates_removed: number
    /** Records closed by the stopping rule without screening. */
    marked_ineligible_by_automation: number
  }
  screening: {
    records_screened: number
    records_excluded: number
    records_screened_elsewhere: number
  }
  retrieval: { reports_sought: number; reports_not_retrieved: number }
  eligibility: {
    reports_assessed: number
    reports_excluded: number
    exclusion_reasons: Array<{ reason: string; count: number }>
  }
  included: { studies_included: number }
  /** Suggested methods sentence; null unless prioritized screening was used. */
  screening_method: string | null
  screening_method_reference?: string | null
}

export type ExportFormat = 'csv' | 'ris'

// Audit
export interface AuditEvent {
  id: number
  project_id: number
  user_id: number | null
  action: string
  entity_type: string
  entity_id: number | null
  details: Record<string, unknown> | null
  created_at: string
}

// WebSocket types
export type MessageType =
  | 'text'
  | 'join_room'
  | 'leave_room'
  | 'room_message'
  | 'broadcast'
  | 'error'
  | 'info'
  | 'notification'

export type NotificationLevel = 'info' | 'success' | 'warning' | 'error'

export interface WebSocketMessage {
  type: MessageType
  data: any
  room?: string
}

export interface WebSocketResponse {
  type: MessageType
  message: string
  data?: {
    level?: NotificationLevel
    notification?: boolean
    project_id?: number
    user_id?: number
    rooms?: string[]
    [key: string]: any
  }
  room?: string
}

export interface ToastNotification {
  id: string
  message: string
  level: NotificationLevel
  duration?: number
  timestamp: number
  /** Optional button rendered in the toast (e.g. "Undo"). */
  action?: ToastAction
}

export interface ToastAction {
  label: string
  onClick: () => void
}

// Full-text retrieval
export interface FullTextSourceAttempt {
  source: string
  status: 'success' | 'not_configured' | 'not_available' | 'error'
  detail?: string | null
}

export interface FullTextRetrievalResult {
  article_id: number
  retrieved: boolean
  source?: string | null
  error?: string | null
  attempts: FullTextSourceAttempt[]
}

export interface RetrieveFullTextBulkResponse {
  message: string
  count: number
}

export interface SkipTitleAbstractResponse {
  moved: number
  retrieval_queued: number
}

export interface MyProjectRole {
  project_id: number
  user_id: number
  role: ProjectRole
}

// Billing types
export interface BillingUsage {
  used: number
  limit: number
  /** 'account': free allowance shared by the owner's projects without a pass */
  scope: 'project' | 'account'
}

export interface PassOption {
  tier: string
  label: string
  fulltext_limit: number
  amount_cents: number
  kind: 'new' | 'renewal' | 'upgrade'
}

export interface BillingStatus {
  billing_enabled: boolean
  plan: string
  plan_label: string
  active: boolean
  read_only: boolean
  expires_at: string | null
  full_text: BillingUsage
  title_abstract: BillingUsage
  dual_screening_allowed: boolean
  currency: string
  options: PassOption[]
  /** False until Stripe is set up: passes are then granted by an admin */
  online_payment: boolean
}

export interface AccountProject {
  id: number
  name: string
  plan: string
  plan_label: string
  active: boolean
  read_only: boolean
  expires_at: string | null
  full_text_used: number
  /** null: the project draws on the owner's free allowance */
  full_text_limit: number | null
  /** What the owner can buy for this project now; null: nothing (more) to buy */
  purchase: PassOption['kind'] | null
}

/** The signed-in user's free allowance and the passes of the projects they own. */
export interface AccountBilling {
  billing_enabled: boolean
  currency: string
  free_full_text: BillingUsage
  free_title_abstract: BillingUsage
  projects: AccountProject[]
}

export interface PublicPlans {
  billing_enabled: boolean
  currency: string
  pass_duration_days: number
  free: { fulltext_limit: number }
  tiers: { tier: string; label: string; fulltext_limit: number; price_cents: number }[]
}

// Admin types
export interface AdminPage<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export type AdminProjectState = 'free' | 'active' | 'expiring' | 'expired'

export interface AdminPlan {
  tier: string
  fulltext_limit: number
  activated_at: string
  expires_at: string
  source: 'stripe' | 'admin'
  amount_paid_cents: number
  active: boolean
}

export interface AdminProject {
  id: number
  name: string
  owner_id: number
  owner_email: string | null
  owner_name: string | null
  created_at: string | null
  article_count: number
  ai_fulltext_used: number
  plan: AdminPlan | null
  state: AdminProjectState
}

export interface AdminUser {
  id: number
  email: string
  name: string
  is_active: boolean
  is_superuser: boolean
  is_verified: boolean
  created_at: string | null
  project_count: number
  active_passes: number
  ai_fulltext_used: number
}

export interface AdminUserDetail extends AdminUser {
  projects: AdminProject[]
  payments_total_cents: number
}

export type PaymentStatus =
  | 'paid'
  | 'partially_refunded'
  | 'refunded'
  /** Paid, but no pass could be applied: refund it or change the pass by hand. */
  | 'needs_review'
  | 'disputed'
  | 'dispute_lost'

export interface AdminPayment {
  id: number
  created_at: string
  project_id: number | null
  project_name: string
  user_id: number | null
  user_email: string | null
  tier: string
  kind: string
  amount_cents: number
  refunded_cents: number
  currency: string
  status: PaymentStatus
  dashboard_url: string | null
}

export interface AdminOverview {
  users_total: number
  users_new_30d: number
  projects_total: number
  active_passes: number
  expiring_30d: number
  revenue_month_cents: number
  revenue_total_cents: number
  payments_month: number
  ai_fulltext_month: number
  ai_title_abstract_month: number
  ai_tokens_month: number
  ai_cost_month_usd: number
  currency: string
}

export type AiUsageGroupBy = 'activity' | 'stage' | 'article' | 'user' | 'project' | 'model' | 'day' | 'month'
export type AiActivity = 'screening_single' | 'screening_batch' | 'screening_lookahead'

export interface AiUsageFilters {
  start?: string
  end?: string
  project_id?: number
  user_id?: number
  activity?: AiActivity | ''
  stage?: Exclude<ScreeningStage, 'completed'> | ''
  model?: string
}

export interface AiUsageTotals {
  runs: number
  failed_runs: number
  articles: number
  requests: number
  input_tokens: number
  output_tokens: number
  cache_read_tokens: number
  cache_write_tokens: number
  total_tokens: number
  cost_usd: number
  unpriced_runs: number
}

export interface AiUsageGroup extends AiUsageTotals {
  key: string | null
  label: string
  project_id: number | null
}

export interface AiUsageReport {
  group_by: AiUsageGroupBy
  totals: AiUsageTotals
  groups: AiUsageGroup[]
  group_count: number
}
