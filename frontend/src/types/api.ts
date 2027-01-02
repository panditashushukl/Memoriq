export type SrsRating = "again" | "hard" | "medium" | "easy";
export type QuestionType = "mcq" | "qa";
export type ThemePreference = "light" | "dark" | "system";
export type UserRole = "user" | "admin";
export type SessionScope = "folder" | "random_folder" | "all";
export type QueueStatus = "pending" | "requeued" | "done";
export type SessionStatus = "active" | "completed" | "abandoned";
export type AssistMode =
  | "explain_deeper"
  | "eli5_analogy"
  | "why_wrong"
  | "mnemonic"
  | "practical_example"
  | "similar_practice"
  | "custom";

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: unknown;
    request_id?: string;
  };
}

export interface UserPreferences {
  theme: ThemePreference;
  reduced_motion: boolean;
}

export interface UserOut {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  preferences: UserPreferences;
  created_at: string;
}

export interface AuthResponse {
  user: UserOut;
}

export interface TokenPairResponse {
  authenticated: boolean;
  user: UserOut;
}

export interface FolderStats {
  direct_total: number;
  direct_due: number;
  direct_practiced: number;
  subtree_total: number;
  subtree_due: number;
  subtree_practiced: number;
}

export interface FolderOut {
  id: string;
  name: string;
  parent_id: string | null;
  ancestors: string[];
  path_names: string[];
  breadcrumb: string;
  depth: number;
  color: string | null;
  stats: FolderStats;
  created_at: string;
  updated_at: string;
}

export interface FolderTreeNode extends FolderOut {
  children: FolderTreeNode[];
}

export interface FolderListResponse {
  folders: FolderOut[];
  tree: FolderTreeNode[];
}

export interface FolderDeleteResponse {
  deleted_folder_ids: string[];
  deleted_folders_count: number;
  deleted_questions_count: number;
}

export interface FolderCountDelta {
  folder_id: string;
  total_delta: number;
  due_delta: number;
  practiced_delta: number;
}

export interface McqOption {
  id: string;
  text: string;
  is_correct: boolean;
  explanation?: string | null;
}

export interface McqOptionDraft {
  id?: string;
  text: string;
  is_correct: boolean;
  explanation?: string | null;
}

export interface SrsState {
  next_due_at: string;
  last_rating: SrsRating | null;
  times_practiced: number;
  last_practiced_at: string | null;
  last_interval_seconds?: number | null;
  is_practiced: boolean;
}

export interface QuestionOut {
  id: string;
  folder_id: string;
  folder_name?: string | null;
  folder_breadcrumb?: string | null;
  type: QuestionType;
  question_text?: string | null;
  options?: McqOption[] | null;
  front?: string | null;
  back?: string | null;
  image_ids?: string[];
  srs: SrsState;
  created_at: string;
  updated_at: string;
}

export interface QuestionMutationResponse {
  question: QuestionOut;
  folder_deltas: FolderCountDelta[];
}

export interface QuestionDeleteResponse {
  deleted_id: string;
  folder_deltas: FolderCountDelta[];
}

export interface QuestionListResponse {
  items: QuestionOut[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ItemValidationError {
  index: number;
  field: string;
  message: string;
}

export interface ValidateJsonResponse {
  valid: boolean;
  valid_count: number;
  error_count: number;
  errors: ItemValidationError[];
}

export interface BulkCreateResponse {
  inserted_count: number;
  questions: QuestionOut[];
  folder_deltas: FolderCountDelta[];
}

export interface BulkMoveQuestionsResponse {
  moved_count: number;
  skipped_count: number;
  target_folder_id: string;
  folder_deltas: FolderCountDelta[];
}

export interface ScheduleOption {
  seconds: number;
  label: string;
}

export interface ScheduleOptions {
  again: ScheduleOption;
  hard: ScheduleOption;
  medium: ScheduleOption;
  easy: ScheduleOption;
}

export interface QueueItemOut {
  question_id: string;
  scheduled_for: string;
  status: QueueStatus;
  attempts: number;
  last_rating: SrsRating | null;
  schedule_options?: ScheduleOptions | null;
}

export interface SessionOut {
  id: string;
  scope: SessionScope;
  target_folder_id: string | null;
  target_folder_name: string | null;
  include_subfolders: boolean;
  queue: QueueItemOut[];
  cursor: number;
  completed_count: number;
  total_initial_count: number;
  remaining_count: number;
  due_now_in_session: number;
  status: SessionStatus;
  created_at: string;
  updated_at: string;
}

export interface SessionHydratedResponse {
  session: SessionOut;
  questions: QuestionOut[];
  schedule_options_by_question: Record<string, ScheduleOptions>;
  has_more: boolean;
}

export interface ReviewResponse {
  idempotent_replay: boolean;
  question_id: string;
  rating: SrsRating;
  srs: SrsState;
  interval_seconds: number;
  interval_label: string;
  requeued: boolean;
  requeue_at: string | null;
  next_schedule_options?: ScheduleOptions | null;
  session: SessionOut;
  folder_deltas: FolderCountDelta[];
}

export interface RatingBreakdown {
  again: number;
  hard: number;
  medium: number;
  easy: number;
  unrated: number;
}

export interface DashboardOut {
  total_questions: number;
  due_now: number;
  practiced_count: number;
  reviewed_today: number;
  folder_count: number;
  rating_breakdown: RatingBreakdown;
  active_session: SessionOut | null;
  due_preview: QuestionOut[];
  root_folders: FolderOut[];
}

export interface DraftQuestion {
  type: QuestionType;
  question_text?: string | null;
  options?: McqOptionDraft[] | null;
  front?: string | null;
  back?: string | null;
  image_attribution?: string | null;
  image_source_url?: string | null;
}

export interface BatchGenerateRequest {
  folder_id: string;
  source_type: "topic" | "notes" | "raw_text";
  source_content: string;
  count: number;
  question_type: "mcq" | "qa" | "mixed";
  difficulty: "easy" | "medium" | "hard" | "mixed";
  mcq_option_count: number;
  include_explanations: boolean;
  include_fill_in_blank: boolean;
}

export interface BatchGenerateResponse {
  questions: DraftQuestion[];
  requested_count: number;
  valid_count: number;
  dropped_count: number;
  warnings: string[];
  folder_breadcrumb: string;
}

export type AiJobStatus = "queued" | "running" | "completed" | "failed";

export interface AiJobOut {
  id: string;
  folder_id: string;
  folder_breadcrumb: string;
  status: AiJobStatus;
  stage_message: string;
  progress_step: number;
  total_steps: number;
  requested_count: number;
  valid_count: number;
  questions: DraftQuestion[];
  warnings: string[];
  error_message: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface AiNoteOut {
  id: string;
  question_id: string;
  mode: AssistMode;
  selected_option_id: string | null;
  user_prompt: string | null;
  content: string;
  is_pinned: boolean;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AiNoteListResponse {
  notes: AiNoteOut[];
}

export type NotificationType =
  | "ai_batch_ready"
  | "ai_batch_failed"
  | "anki_import_ready"
  | "anki_import_failed"
  | "system_info";

export interface NotificationOut {
  id: string;
  type: NotificationType;
  title: string;
  message: string;
  action_url: string | null;
  is_read: boolean;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationOut[];
  total: number;
  unread_count: number;
  page: number;
  limit: number;
  total_pages: number;
}

export interface AdminOverviewOut {
  total_users: number;
  active_users: number;
  total_folders: number;
  total_questions: number;
  mcq_count: number;
  qa_count: number;
  total_reviews: number;
}

export interface AdminUserSummary {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  folder_count: number;
  question_count: number;
  practiced_count: number;
  last_active_at: string | null;
}

export interface AdminUserListResponse {
  items: AdminUserSummary[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
}

export interface AdminUserFoldersResponse {
  user: AdminUserSummary;
  folders: FolderOut[];
  tree: FolderTreeNode[];
}

export interface AdminQuestionItem extends QuestionOut {
  owner_id: string;
  owner_name: string;
  owner_email: string;
}

export interface AdminQuestionListResponse {
  items: AdminQuestionItem[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
  folder_name?: string | null;
  folder_breadcrumb?: string | null;
}

export type AnkiCardSourceKind = "basic" | "cloze" | "roundtrip_mcq";

export interface AnkiPreviewFolder {
  key: string;
  name: string;
  parent_key: string | null;
  path_names: string[];
  breadcrumb: string;
  depth: number;
  direct_card_count: number;
  subtree_card_count: number;
}

export interface AnkiPreviewFolderNode extends AnkiPreviewFolder {
  children: AnkiPreviewFolderNode[];
}

export interface AnkiPreviewCard {
  key: string;
  folder_key: string;
  type: QuestionType;
  front?: string | null;
  back?: string | null;
  question_text?: string | null;
  options?: McqOptionDraft[] | null;
  source_kind: AnkiCardSourceKind;
  warnings: string[];
}

export interface AnkiImportPreviewResponse {
  preview_token: string;
  expires_at: string;
  source_filename: string;
  root_folder_names: string[];
  folders: AnkiPreviewFolder[];
  tree: AnkiPreviewFolderNode[];
  cards: AnkiPreviewCard[];
  total_folders: number;
  total_cards: number;
  qa_count: number;
  mcq_count: number;
  skipped_cards_count: number;
  skipped_media_count: number;
  imported_media_count?: number;
  warnings: string[];
}

export type ImageSource = "upload" | "anki_import" | "web_search";

export interface ImageOut {
  id: string;
  url: string;
  markdown: string;
  content_type: string;
  ext: string;
  size_bytes: number;
  original_filename: string;
  alt_text?: string | null;
  source: ImageSource;
  source_url?: string | null;
  attribution?: string | null;
  created_at: string;
}

export interface ImageSearchResult {
  title: string;
  image_url: string;
  thumbnail_url: string;
  content_type: string;
  width?: number | null;
  height?: number | null;
  source_page_url?: string | null;
  attribution?: string | null;
}

export interface ImageSearchResponse {
  query: string;
  results: ImageSearchResult[];
}

export interface AnkiImportCommitRequest {
  preview_token?: string;
  parent_folder_id?: string | null;
  root_rename?: string | null;
  merge_existing: boolean;
  excluded_folder_keys: string[];
  excluded_card_keys: string[];
}

export interface AnkiImportCommitResponse {
  created_folders_count: number;
  merged_folders_count: number;
  imported_questions_count: number;
  skipped_questions_count: number;
  root_folder_ids: string[];
  primary_folder_id: string | null;
  primary_folder_name: string | null;
  folder_deltas: FolderCountDelta[];
  notification_created: boolean;
}
