import { ScoreStatus, VerdictType } from '../types';

/** Props for the reusable ScoreCard component shared by HR and Candidate views. */
interface ScoreCardProps {
  title: string;
  subtitle?: string;
  similarityScore: number | null;
  evaluationScore: number | null;
  verdict: VerdictType | null;
  strengths: string[];
  weaknesses: string[];
  explanation: string | null;
  status: ScoreStatus;
}

/** Map an AI verdict to its corresponding CSS badge class. */
function verdictBadgeClass(verdict: VerdictType | null): string {
  switch (verdict) {
    case 'Strong Match':
      return 'badge-success';
    case 'Potential Match':
      return 'badge-warning';
    case 'Low Match':
      return 'badge-danger';
    default:
      return 'badge-neutral';
  }
}

/** Displays separate AI Evaluation and Semantic Similarity scores, verdict, and evidence. */
export function ScoreCard({
  title,
  subtitle,
  similarityScore,
  evaluationScore,
  verdict,
  strengths,
  weaknesses,
  explanation,
  status,
}: ScoreCardProps) {
  return (
    <div className="card stack-sm">
      <div className="row-between">
        <div>
          <h3 className="card-title">{title}</h3>
          {subtitle && <div className="meta-text">{subtitle}</div>}
        </div>

        {status === 'Failed' ? (
          <span className="badge badge-danger">Evaluation Failed</span>
        ) : (
          <span className={`badge ${verdictBadgeClass(verdict)}`}>{verdict || status}</span>
        )}
      </div>

      <div className="score-metrics">
        <div>
          <div className="metric-label">AI Evaluation Score</div>
          <div className="metric-value">
            {evaluationScore !== null ? `${Math.round(evaluationScore)} / 100` : 'N/A'}
          </div>
        </div>

        <div>
          <div className="metric-label">Semantic Similarity</div>
          <div className="metric-value-primary">
            {similarityScore !== null ? `${(similarityScore * 100).toFixed(1)}%` : 'N/A'}
          </div>
        </div>
      </div>

      {explanation && (
        <div className="body-text">
          <strong>AI Explanation:</strong> {explanation}
        </div>
      )}

      {(strengths.length > 0 || weaknesses.length > 0) && (
        <div className="feedback-grid">
          {strengths.length > 0 && (
            <div className="feedback-box-strengths">
              <strong style={{ fontSize: '0.85rem', color: '#166534' }}>Strengths</strong>
              <ul className="feedback-list" style={{ color: '#14532d' }}>
                {strengths.map((s, idx) => (
                  <li key={idx}>{s}</li>
                ))}
              </ul>
            </div>
          )}

          {weaknesses.length > 0 && (
            <div className="feedback-box-weaknesses">
              <strong style={{ fontSize: '0.85rem', color: '#9a3412' }}>Weaknesses / Gaps</strong>
              <ul className="feedback-list" style={{ color: '#7c2d12' }}>
                {weaknesses.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
