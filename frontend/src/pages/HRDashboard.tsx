import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { fetchHRJobs, updateJob } from '../services/api';
import { Job } from '../types';
import { JobCard } from '../components/JobCard';

/** HR home screen listing posted jobs with active/inactive toggles and candidate links. */
export function HRDashboard() {
  const { session } = useAuth();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatingJobId, setUpdatingJobId] = useState<string | null>(null);

  useEffect(() => {
    if (!session?.access_token) return;
    setLoading(true);
    fetchHRJobs(session.access_token)
      .then(setJobs)
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load jobs'))
      .finally(() => setLoading(false));
  }, [session?.access_token]);

  const handleToggleActive = async (job: Job) => {
    if (!session?.access_token) return;
    setUpdatingJobId(job.id);
    setError(null);
    try {
      const updated = await updateJob(session.access_token, job.id, {
        is_active: !job.is_active,
      });
      setJobs((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update job');
    } finally {
      setUpdatingJobId(null);
    }
  };

  return (
    <div className="stack-lg">
      <div className="row-between">
        <div>
          <h1 className="page-title">HR Job Postings</h1>
          <p className="page-subtitle">
            Create and manage active job postings for AI candidate matching.
          </p>
        </div>

        <Link to="/hr/jobs/new" className="btn btn-primary">
          <Plus size={17} />
          Create Job
        </Link>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <p className="meta-text">Loading job postings...</p>
      ) : jobs.length === 0 ? (
        <div className="empty-state">
          You have not posted any jobs yet. Click <strong>Create Job</strong> to post your first opening.
        </div>
      ) : (
        <div className="stack-md">
          {jobs.map((job) => (
            <JobCard
              key={job.id}
              job={job}
              onToggleActive={handleToggleActive}
              updating={updatingJobId === job.id}
            />
          ))}
        </div>
      )}
    </div>
  );
}
