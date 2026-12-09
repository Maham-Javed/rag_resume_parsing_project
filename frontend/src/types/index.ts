export type UserRole = 'HR' | 'Candidate';

export type ProcessingStatus = 'Pending' | 'Processing' | 'Completed' | 'Failed';
export type VerdictType = 'Strong Match' | 'Potential Match' | 'Low Match';
export type ScoreStatus = 'Pending' | 'Completed' | 'Failed';

export interface UserProfile {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
}

export interface Job {
  id: string;
  created_by: string;
  title: string;
  description: string;
  is_active: boolean;
  has_embedding: boolean;
  created_at: string;
}

export interface JobCreatePayload {
  title: string;
  description: string;
  is_active: boolean;
}

export interface JobUpdatePayload {
  title?: string;
  description?: string;
  is_active?: boolean;
}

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

export interface ResumeStatusResponse {
  id: string;
  processing_status: ProcessingStatus;
}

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
