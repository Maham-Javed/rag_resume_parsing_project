import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { FileText } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import {
  fetchCandidateResumes,
  fetchResumeStatus,
  retryResumeProcessing,
  uploadResume,
} from '../services/api';
import { ProcessingStatus, Resume } from '../types';
import { ResumeUpload } from '../components/ResumeUpload';

/** Map a resume processing status to its corresponding CSS badge class. */
function statusBadgeClass(status: ProcessingStatus): string {
  switch (status) {
    case 'Completed':
      return 'badge-success';
    case 'Failed':
      return 'badge-danger';
    case 'Processing':
      return 'badge-info';
    default:
      return 'badge-warning';
  }
}

/** Candidate home screen for uploading PDF resumes, polling status, and viewing results. */
export function CandidateDashboard() {
  const { session } = useAuth();
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadResumes = async () => {
    if (!session?.access_token) return;
    try {
      const data = await fetchCandidateResumes(session.access_token);
      setResumes(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load resumes');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadResumes();
  }, [session?.access_token]);

  // Poll status while any resume is Pending or Processing
  useEffect(() => {
    if (!session?.access_token) return;
    const inFlight = resumes.filter(
      (r) => r.processing_status === 'Pending' || r.processing_status === 'Processing',
    );
    if (inFlight.length === 0) return;

    const timer = setInterval(async () => {
      if (!session?.access_token) return;
      let shouldReload = false;
      for (const item of inFlight) {
        try {
          const statusResp = await fetchResumeStatus(session.access_token, item.id);
          if (statusResp.processing_status !== item.processing_status) {
            shouldReload = true;
          }
        } catch {
          // ignore transient poll errors
        }
      }
      if (shouldReload) {
        loadResumes();
      }
    }, 2500);

    return () => clearInterval(timer);
  }, [resumes, session?.access_token]);

  const handleUpload = async (file: File) => {
    if (!session?.access_token) return;
    setUploading(true);
    setError(null);
    try {
      const created = await uploadResume(session.access_token, file);
      setResumes((prev) => [created, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to upload resume');
    } finally {
      setUploading(false);
    }
  };

  const handleRetry = async (resumeId: string) => {
    if (!session?.access_token) return;
    setError(null);
    try {
      const updated = await retryResumeProcessing(session.access_token, resumeId);
      setResumes((prev) =>
        prev.map((r) =>
          r.id === resumeId ? { ...r, processing_status: updated.processing_status } : r,
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to retry resume processing');
    }
  };

  return (
    <div className="stack-lg">
      <div>
        <h1 className="page-title">Candidate Dashboard</h1>
        <p className="page-subtitle">Upload your PDF resume and track extraction status.</p>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <ResumeUpload onUpload={handleUpload} uploading={uploading} />

      <div className="stack-sm">
        <h2 className="card-title">Your Uploaded Resumes</h2>

        {loading ? (
          <p className="meta-text">Loading resumes...</p>
        ) : resumes.length === 0 ? (
          <div className="empty-state">No resumes uploaded yet.</div>
        ) : (
          <div className="stack-md">
            {resumes.map((resume) => (
              <div key={resume.id} className="card stack-sm">
                <div className="row-between">
                  <div className="row-gap">
                    <FileText size={18} color="#2563eb" />
                    <div>
                      <strong>{resume.original_filename}</strong>
                      <div className="meta-text">
                        Uploaded {new Date(resume.uploaded_at).toLocaleString()}
                      </div>
                    </div>
                  </div>

                  <div className="row-gap">
                    <span className={`badge ${statusBadgeClass(resume.processing_status)}`}>
                      {resume.processing_status}
                    </span>

                    {resume.processing_status === 'Completed' && (
                      <Link
                        to={`/candidate/resumes/${resume.id}/results`}
                        className="btn btn-primary"
                      >
                        View Matching Results
                      </Link>
                    )}

                    {resume.processing_status === 'Failed' && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => handleRetry(resume.id)}
                      >
                        Retry Processing
                      </button>
                    )}
                  </div>
                </div>

                {resume.raw_text && (
                  <p className="raw-preview">
                    {resume.raw_text.length > 320
                      ? `${resume.raw_text.slice(0, 320)}...`
                      : resume.raw_text}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
