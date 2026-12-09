import { FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { createJob } from '../services/api';

/** HR form page for creating a new job posting and generating its Gemini embedding. */
export function CreateJob() {
  const { session } = useAuth();
  const navigate = useNavigate();

  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!session?.access_token) return;

    setError(null);
    setSubmitting(true);

    try {
      await createJob(session.access_token, {
        title,
        description,
        is_active: isActive,
      });
      navigate('/hr');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create job');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="stack-md" style={{ maxWidth: 680 }}>
      <Link to="/hr" className="back-link">
        <ArrowLeft size={16} />
        Back to HR Dashboard
      </Link>

      <div className="card-lg stack-md">
        <div>
          <h1 className="page-title" style={{ fontSize: '1.35rem' }}>
            Create New Job Posting
          </h1>
          <p className="page-subtitle">
            Include key responsibilities and required skills. A Gemini embedding will be generated automatically.
          </p>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit} className="stack-md">
          <label className="field-label">
            Job Title
            <input
              type="text"
              className="input"
              required
              minLength={2}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Senior Backend Python Engineer"
            />
          </label>

          <label className="field-label">
            Job Description &amp; Requirements
            <textarea
              className="textarea"
              required
              minLength={10}
              rows={8}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe role responsibilities, required technical skills, experience level, and qualifications..."
            />
          </label>

          <label className="row-gap" style={{ fontSize: '0.9rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
            />
            Active (available for automatic candidate matching)
          </label>

          <div className="row-end">
            <Link to="/hr" className="btn btn-secondary">
              Cancel
            </Link>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Creating & Generating Embedding...' : 'Create Job'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
