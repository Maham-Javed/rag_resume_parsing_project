import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { fetchResumeDetails, fetchResumeResults } from '../services/api';
import { Resume, ResumeResult, VerdictType } from '../types';
import { ScoreCard } from '../components/ScoreCard';

/** Candidate page showing all AI job matching results for a resume with filter and sort controls. */
export function ResumeResults() {
  const { resumeId } = useParams<{ resumeId: string }>();
  const { session } = useAuth();

  const [resume, setResume] = useState<Resume | null>(null);
  const [results, setResults] = useState<ResumeResult[]>([]);
  const [verdictFilter, setVerdictFilter] = useState<'All' | VerdictType>('All');
  const [sortBy, setSortBy] = useState<'evaluation' | 'similarity'>('evaluation');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!session?.access_token || !resumeId) return;
    setLoading(true);
    Promise.all([
      fetchResumeDetails(session.access_token, resumeId),
      fetchResumeResults(session.access_token, resumeId),
    ])
      .then(([resData, resultsData]) => {
        setResume(resData);
        setResults(resultsData);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load results'))
      .finally(() => setLoading(false));
  }, [session?.access_token, resumeId]);

  const filteredAndSorted = useMemo(() => {
    const filtered =
      verdictFilter === 'All'
        ? results
        : results.filter((r) => r.verdict === verdictFilter);

    return [...filtered].sort((a, b) => {
      if (sortBy === 'similarity') {
        return (b.similarity_score ?? -1) - (a.similarity_score ?? -1);
      }
      return (b.evaluation_score ?? -1) - (a.evaluation_score ?? -1);
    });
  }, [results, verdictFilter, sortBy]);

  return (
    <div className="stack-lg">
      <Link to="/candidate" className="back-link">
        <ArrowLeft size={16} />
        Back to Candidate Dashboard
      </Link>

      <div className="row-between">
        <div>
          <h1 className="page-title">Matching Job Results</h1>
          {resume && (
            <p className="page-subtitle">
              Resume: <strong>{resume.original_filename}</strong> · Status:{' '}
              <strong>{resume.processing_status}</strong>
            </p>
          )}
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
            onChange={(e) => setSortBy(e.target.value as 'evaluation' | 'similarity')}
          >
            <option value="evaluation">Sort by Evaluation Score</option>
            <option value="similarity">Sort by Similarity Score</option>
          </select>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <p className="meta-text">Loading matching results...</p>
      ) : filteredAndSorted.length === 0 ? (
        <div className="empty-state">No matching job evaluations found yet.</div>
      ) : (
        <div className="stack-md">
          {filteredAndSorted.map((item) => (
            <ScoreCard
              key={item.id}
              title={item.job_title}
              subtitle={item.is_active ? 'Active Job' : 'Inactive Job'}
              similarityScore={item.similarity_score}
              evaluationScore={item.evaluation_score}
              verdict={item.verdict}
              strengths={item.strengths}
              weaknesses={item.weaknesses}
              explanation={item.explanation}
              status={item.status}
            />
          ))}
        </div>
      )}
    </div>
  );
}
