export interface User {
  id: string;
  email: string;
  full_name: string;
  role: "user" | "admin";
  retention_days: number;
  created_at: string;
}

export interface UserSubscription {
  id: string;
  plan_code: string;
  plan_name: string;
  plan_price_inr?: number;
  plan_sort_order?: number;
  status: string;
  payment_mode: "test" | "live";
  current_period_start: string;
  current_period_end: string;
  cancel_at_period_end: boolean;
  minutes_allowance: string | number;
  minutes_used: string | number;
  minutes_reserved: string | number;
  minutes_remaining: string | number;
  renders_completed: number;
  max_video_seconds: number;
  watermark_enabled: boolean;
  export_resolution?: string;
}

export interface SubscriptionHistoryItem {
  id: string;
  plan_code: string;
  plan_name: string;
  status: string;
  payment_mode: "test" | "live";
  cancel_at_period_end: boolean;
  minutes_used: number;
  minutes_allowance: number;
  current_period_start: string;
  current_period_end: string;
  created_at: string;
}

export interface SubscriptionPlan {
  id: string;
  code: string;
  name: string;
  description: string;
  price_inr: number;
  monthly_minutes: string | number;
  max_video_seconds: number;
  max_renders_per_period: number | null;
  watermark_enabled: boolean;
  is_active: boolean;
  sort_order?: number;
}

export interface TimeRange {
  start_sec: number;
  end_sec: number;
}

export interface SubtitleSegment {
  start_sec: number;
  end_sec: number;
  text: string;
}

export interface TextOverlayAction {
  kind: "title" | "overlay";
  text: string;
  start_sec: number;
  end_sec: number;
  position: "top" | "center" | "bottom" | "top-left" | "top-right" | "bottom-left" | "bottom-right";
  font_size: number;
  color: string;
}

export interface UnsupportedRequest {
  request: string;
  reason: string;
  suggested_alternative: string;
}

export interface RetainedClip {
  start_sec: number;
  end_sec: number;
  reason: string;
  emphasis: boolean;
}

export interface RemovedSection {
  start_sec: number;
  end_sec: number;
  reason: string;
}

export interface EmphasisMoment {
  start_sec: number;
  end_sec: number;
  label: string;
  effect: "zoom_in" | "title_callout" | "highlight_caption";
}

export interface ReframeKeyframe {
  time_sec: number;
  focus_x_norm: number;
  focus_y_norm: number;
}

export interface SmartReframeConfig {
  enabled: boolean;
  target_aspect_ratio: "original" | "9:16" | "16:9" | "1:1";
  default_focus_x_norm: number;
  default_focus_y_norm: number;
  keyframes: ReframeKeyframe[];
}

export interface EditingPreset {
  id: string;
  name: string;
  description: string;
  editing_style: string;
  aspect_ratio: string;
  prompt_template: string;
}

export interface VideoIntelligenceReport {
  metadata: Record<string, unknown>;
  scenes: Array<{ scene_index: number; start_sec: number; end_sec: number; duration_sec: number }>;
  transcript: SubtitleSegment[];
  transcription_provider: string;
  transcription_warning: string | null;
  silences: TimeRange[];
  filler_words: Array<{ word: string; start_sec: number; end_sec: number; context: string }>;
  important_moments: Array<{ start_sec: number; end_sec: number; score: number; reason: string }>;
  face_tracking: {
    faces_detected_frames: number;
    sampled_frames: number;
    primary_focus_x_norm: number;
    primary_focus_y_norm: number;
  };
  warnings: string[];
}

export interface AnalysisJob {
  id: string;
  project_id: string;
  status: "queued" | "processing" | "completed" | "failed";
  progress_pct: number;
  current_step: string;
  result_json: VideoIntelligenceReport | null;
  error_message: string | null;
  retry_count: number;
  created_at: string;
}

export interface EditPlan {
  summary: string;
  preset_id?: string | null;
  editing_style?: "talking_head" | "fast_paced" | "cinematic" | "highlight_reel" | "minimal";
  recommended_duration_sec?: number | null;
  retained_clips?: RetainedClip[];
  removed_sections?: RemovedSection[];
  emphasis_moments?: EmphasisMoment[];
  smart_reframe?: SmartReframeConfig;
  trim: {
    enabled: boolean;
    start_sec: number;
    end_sec: number | null;
    cut_segments: TimeRange[];
  };
  remove_pauses: {
    enabled: boolean;
    min_silence_sec: number;
    silence_threshold_db: number;
    padding_sec: number;
  };
  subtitles: {
    enabled: boolean;
    language: string;
    font_size: number;
    position: "bottom" | "top" | "center";
    segments: SubtitleSegment[];
  };
  text_overlays: TextOverlayAction[];
  logo_overlay: {
    enabled: boolean;
    position: "top-left" | "top-right" | "bottom-left" | "bottom-right";
    scale: number;
    opacity: number;
  };
  crop: {
    aspect_ratio: "original" | "9:16" | "16:9" | "1:1";
    focus: "center" | "top" | "bottom" | "left" | "right";
  };
  audio_cleanup: {
    volume_db: number;
    noise_reduction: boolean;
    normalize_loudness: boolean;
  };
  background_music: {
    enabled: boolean;
    music_volume: number;
    original_volume: number;
    ducking: boolean;
  };
  transitions: {
    enabled: boolean;
    transition_type: "crossfade" | "fade_black" | "dissolve";
    duration_sec: number;
  };
  unsupported_requests: UnsupportedRequest[];
  estimated_output_duration_sec: number | null;
}

export interface Project {
  id: string;
  title: string;
  prompt: string;
  preset_id?: string | null;
  status: string;
  analysis_status?: "pending" | "queued" | "processing" | "completed" | "failed";
  analysis_json?: VideoIntelligenceReport | null;
  source_filename: string | null;
  source_mime_type: string | null;
  source_size_bytes: number | null;
  source_duration_seconds: number | null;
  source_width: number | null;
  source_height: number | null;
  source_fps: number | null;
  has_logo: boolean;
  has_music: boolean;
  edit_plan_json: EditPlan | null;
  plan_version: number;
  estimated_charge_minutes: string | number;
  source_preview_url: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RenderJob {
  id: string;
  project_id: string;
  plan_version: number;
  status: "queued" | "processing" | "completed" | "failed";
  progress_pct: number;
  current_step: string;
  minutes_charged: string | number;
  charge_status: "none" | "reserved" | "charged" | "released";
  watermarked: boolean;
  output_size_bytes: number | null;
  output_duration_seconds: number | null;
  estimated_cost_inr: string | number;
  worker_logs: string;
  error_message: string | null;
  retry_count: number;
  approved_plan_json: EditPlan;
  source_preview_url: string | null;
  output_preview_url: string | null;
  download_url: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface PaymentTransaction {
  id: string;
  plan_code: string;
  amount_inr: number;
  currency: string;
  payment_mode: "test" | "live";
  provider: string;
  razorpay_order_id: string | null;
  razorpay_payment_id: string | null;
  status: string;
  created_at: string;
}
