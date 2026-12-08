/**
 * Typed API interfaces and domain models matching backend Pydantic schemas.
 */

export type GenerationStatus = 'pending' | 'processing' | 'retrying' | 'completed' | 'failed';

export interface ProductInput {
  product_name: string;
  product_image_url: string;
  product_description: string;
  target_audience: string;
  key_benefits: string[];
  desired_tone: string;
}

export interface JobSubmissionResponse {
  job_id: string;
  status: GenerationStatus;
  status_url: string;
  created_at: string;
}

export interface JobStatusResponse {
  job_id: string;
  status: GenerationStatus;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  retry_count: number;
  max_retries: number;
  error_message: string | null;
  error_category: string | null;
  status_url: string;
  result_url: string | null;
  artifact_url: string | null;
}

export interface JobResultResponse {
  job_id: string;
  status: GenerationStatus;
  headline: string;
  supporting_text: string;
  cta: string;
  visual_direction: string;
  artifact_url: string;
  completed_at: string;
}

export interface ApiValidationErrorDetail {
  loc?: (string | number)[];
  msg?: string;
  type?: string;
}

export interface ApiErrorResponse {
  detail: string;
  error_code: string;
  status_code: number;
  timestamp: string;
  details?: {
    errors?: ApiValidationErrorDetail[];
    [key: string]: unknown;
  };
}

export interface HealthCheckResponse {
  status: string;
  environment: string;
  database: string;
  version: string;
  timestamp: string;
}
