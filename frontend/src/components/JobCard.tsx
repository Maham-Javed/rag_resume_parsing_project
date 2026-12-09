import { Link } from 'react-router-dom';
import { Job } from '../types';

/** Props for the JobCard component. */
interface JobCardProps {
  job: Job;
  onToggleActive: (job: Job) => void;
  updating?: boolean;
}

/** Card displaying an HR job posting summary, embedding status, and actions. */
export function JobCard({ job, onToggleActive, updating = false }: JobCardProps) {
  return (
    <div className="card stack-sm">
      <div className="row-between">
        <div>
          <h3 className="card-title">{job.title}</h3>
          <span className="meta-text">
            Posted {new Date(job.created_at).toLocaleDateString()}
            {job.has_embedding ? ' · Embedding Ready' : ' · No Embedding'}
          </span>
        </div>

        <span className={`badge ${job.is_active ? 'badge-success' : 'badge-neutral'}`}>
          {job.is_active ? 'Active' : 'Inactive'}
        </span>
      </div>

      <p className="body-text">
        {job.description.length > 260 ? `${job.description.slice(0, 260)}...` : job.description}
      </p>

      <div className="row-end">
        <Link to={`/hr/jobs/${job.id}/candidates`} className="btn btn-outline-primary">
          View Candidates
        </Link>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={updating}
          onClick={() => onToggleActive(job)}
        >
          {job.is_active ? 'Deactivate' : 'Activate'}
        </button>
      </div>
    </div>
  );
}
