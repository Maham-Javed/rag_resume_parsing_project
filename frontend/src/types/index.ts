/** Supported application roles stored in public.users. */
export type UserRole = 'HR' | 'Candidate';

/** Background processing lifecycle states for uploaded resumes. */
export type ProcessingStatus = 'Pending' | 'Processing' | 'Completed' | 'Failed';

/** AI-generated match classification for a candidate-job evaluation. */
export type VerdictType = 'Strong Match' | 'Potential Match' | 'Low Match';

/** Evaluation record status stored in public.scores. */
export type ScoreStatus = 'Pending' | 'Completed' | 'Failed';

/** Authenticated user profile returned by GET /api/auth/me. */
export interface UserProfile {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
}

/** Job posting record returned by the Jobs API. */
export interface Job {
  id: string;
  created_by: string;
  title: string;
  description: string;
  is_active: boolean;
  has_embedding: boolean;
  created_at: string;
}

/** Request payload for creating a new HR job posting. */
export interface JobCreatePayload {
  title: string;
  description: string;
  is_active: boolean;
}

/** Request payload for partially updating an existing HR job posting. */
export interface JobUpdatePayload {
  title?: string;
  description?: string;
  is_active?: boolean;
}

/** Candidate resume record returned by the Resumes API. */
export interface Resume {
  id: string;
  candidate_id: string;
  file_path: string;
  original_filename: string;
  raw_text?: string | null;
  parsed_data?: Record<string, unknown> | null;
  processing_status: ProcessingStatus;
  uploaded_at: string;
}

/** Lightweight status payload used when polling background resume processing. */
export interface ResumeStatusResponse {
  id: string;
  processing_status: ProcessingStatus;
}

/** Candidate-facing job match and AI evaluation returned by GET /api/resumes/:id/results. */
export interface ResumeResult {
  id: string;
  resume_id: string;
  job_id: string;
  job_title: string;
  job_description: string;
  is_active: boolean;
  similarity_score: number | null;
  evaluation_score: number | null;
  strengths: string[];
  weaknesses: string[];
  verdict: VerdictType | null;
  explanation: string | null;
  status: ScoreStatus;
  created_at: string;
}

/** HR-facing ranked candidate evaluation returned by GET /api/jobs/:id/candidates. */
export interface JobCandidate {
  id: string;
  resume_id: string;
  job_id: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  original_filename: string;
  parsed_data?: Record<string, unknown> | null;
  similarity_score: number | null;
  evaluation_score: number | null;
  strengths: string[];
  weaknesses: string[];
  verdict: VerdictType | null;
  explanation: string | null;
  status: ScoreStatus;
  created_at: string;
}
