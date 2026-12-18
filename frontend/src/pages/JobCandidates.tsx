import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { SortField, useScoreFilterAndSort } from '../hooks/useScoreFilterAndSort';
import { fetchJobCandidates, fetchJobDetails } from '../services/api';
import { Job, JobCandidate, VerdictType } from '../types';
import { ScoreCard } from '../components/ScoreCard';

/** HR page displaying AI-ranked candidates for a job with verdict filtering and score sorting. */
export function JobCandidates() {
  const { jobId } = useParams<{ jobId: string }>();
  const { session } = useAuth();

  const [job, setJob] = useState<Job | null>(null);
  const [candidates, setCandidates] = useState<JobCandidate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const { verdictFilter, setVerdictFilter, sortBy, setSortBy, filteredAndSorted } =
    useScoreFilterAndSort(candidates);

  useEffect(() => {
    if (!session?.access_token || !jobId) return;
    setLoading(true);
    Promise.all([
      fetchJobDetails(session.access_token, jobId),
      fetchJobCandidates(session.access_token, jobId),
    ])
      .then(([jobData, candidatesData]) => {
        setJob(jobData);
        setCandidates(candidatesData);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load candidates'))
      .finally(() => setLoading(false));
  }, [session?.access_token, jobId]);

  return (
    <div className="stack-lg">
      <Link to="/hr" className="back-link">
        <ArrowLeft size={16} />
        Back to HR Dashboard
      </Link>

      <div className="row-between">
        <div>
          <h1 className="page-title">
            {job ? `Candidates for ${job.title}` : 'Ranked Candidates'}
          </h1>
          <p className="page-subtitle">
            AI-evaluated candidates ranked by evaluation score (decision support only).
          </p>
        </div>

        <div className="row-gap">
          <select
            className="select"
            value={verdictFilter}
            onChange={(e) => setVerdictFilter(e.target.value as 'All' | VerdictType)}
          >
            <option value="All">All Verdicts</option>
            <option value="Strong Match">Strong Match</option>
            <option value="Potential Match">Potential Match</option>
            <option value="Low Match">Low Match</option>
          </select>

          <select
            className="select"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortField)}
          >
            <option value="evaluation">Sort by Evaluation Score</option>
            <option value="similarity">Sort by Similarity Score</option>
          </select>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <p className="meta-text">Loading ranked candidates...</p>
      ) : filteredAndSorted.length === 0 ? (
        <div className="empty-state">No candidates have been evaluated for this job yet.</div>
      ) : (
        <div className="stack-md">
          {filteredAndSorted.map((c, index) => (
            <ScoreCard
              key={c.id}
              title={`#${index + 1} · ${c.candidate_name}`}
              subtitle={`${c.candidate_email} · Resume: ${c.original_filename}`}
              similarityScore={c.similarity_score}
              evaluationScore={c.evaluation_score}
              verdict={c.verdict}
              strengths={c.strengths}
              weaknesses={c.weaknesses}
              explanation={c.explanation}
              status={c.status}
            />
          ))}
        </div>
      )}
    </div>
  );
}
