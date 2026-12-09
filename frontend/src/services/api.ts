import { supabase } from './supabase';
import {
  Job,
  JobCandidate,
  JobCreatePayload,
  JobUpdatePayload,
  Resume,
  ResumeResult,
  ResumeStatusResponse,
  UserProfile,
  UserRole,
} from '../types';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

async function getLatestAccessToken(fallbackToken: string): Promise<string> {
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token || fallbackToken;
}

async function authorizedFetch(
  path: string,
  accessToken: string,
  init: RequestInit = {},
): Promise<Response> {
  const token = await getLatestAccessToken(accessToken);
  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${token}`);

  let response = await fetch(`${API_URL}${path}`, { ...init, headers });

  // If the token expired, refresh the Supabase session once and retry
  if (response.status === 401) {
    const { data, error } = await supabase.auth.refreshSession();
    if (!error && data.session?.access_token) {
      headers.set('Authorization', `Bearer ${data.session.access_token}`);
      response = await fetch(`${API_URL}${path}`, { ...init, headers });
    }
  }

  return response;
}

async function parseError(response: Response, fallback: string): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === 'string') {
      return body.detail;
    }
  } catch {
    // ignore JSON parse errors
  }
  return `${fallback} (${response.status})`;
}

export async function signUpUser(
  email: string,
  password: string,
  fullName: string,
  role: UserRole,
): Promise<void> {
  const response = await fetch(`${API_URL}/api/auth/signup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email,
      password,
      full_name: fullName,
      role,
    }),
  });
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to create account'));
  }
}

export async function fetchCurrentUser(accessToken: string): Promise<UserProfile> {
  const response = await authorizedFetch('/api/auth/me', accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to fetch user profile'));
  }
  return response.json();
}

export async function fetchHRJobs(accessToken: string): Promise<Job[]> {
  const response = await authorizedFetch('/api/jobs', accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to load jobs'));
  }
  return response.json();
}

export async function createJob(accessToken: string, payload: JobCreatePayload): Promise<Job> {
  const response = await authorizedFetch('/api/jobs', accessToken, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to create job'));
  }
  return response.json();
}

export async function updateJob(
  accessToken: string,
  jobId: string,
  payload: JobUpdatePayload,
): Promise<Job> {
  const response = await authorizedFetch(`/api/jobs/${jobId}`, accessToken, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to update job'));
  }
  return response.json();
}

export async function uploadResume(accessToken: string, file: File): Promise<Resume> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await authorizedFetch('/api/resumes/upload', accessToken, {
    method: 'POST',
    body: formData,
  });
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to upload resume'));
  }
  return response.json();
}

export async function fetchCandidateResumes(accessToken: string): Promise<Resume[]> {
  const response = await authorizedFetch('/api/resumes', accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to load resumes'));
  }
  return response.json();
}

export async function fetchResumeStatus(
  accessToken: string,
  resumeId: string,
): Promise<ResumeStatusResponse> {
  const response = await authorizedFetch(`/api/resumes/${resumeId}/status`, accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to fetch resume status'));
  }
  return response.json();
}

export async function fetchJobDetails(accessToken: string, jobId: string): Promise<Job> {
  const response = await authorizedFetch(`/api/jobs/${jobId}`, accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to load job details'));
  }
  return response.json();
}

export async function fetchJobCandidates(
  accessToken: string,
  jobId: string,
): Promise<JobCandidate[]> {
  const response = await authorizedFetch(`/api/jobs/${jobId}/candidates`, accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to load job candidates'));
  }
  return response.json();
}

export async function fetchResumeDetails(accessToken: string, resumeId: string): Promise<Resume> {
  const response = await authorizedFetch(`/api/resumes/${resumeId}`, accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to load resume details'));
  }
  return response.json();
}

export async function fetchResumeResults(
  accessToken: string,
  resumeId: string,
): Promise<ResumeResult[]> {
  const response = await authorizedFetch(`/api/resumes/${resumeId}/results`, accessToken);
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to load matching results'));
  }
  return response.json();
}

export async function retryResumeProcessing(
  accessToken: string,
  resumeId: string,
): Promise<ResumeStatusResponse> {
  const response = await authorizedFetch(`/api/resumes/${resumeId}/retry`, accessToken, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(await parseError(response, 'Failed to retry resume processing'));
  }
  return response.json();
}
