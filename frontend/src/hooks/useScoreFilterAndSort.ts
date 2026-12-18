import { useMemo, useState } from 'react';
import { VerdictType } from '../types';

export type SortField = 'evaluation' | 'similarity';

interface ScoreLike {
  verdict: VerdictType | null;
  evaluation_score: number | null;
  similarity_score: number | null;
}

/**
 * Shared React hook for filtering evaluation cards by AI verdict
 * and sorting by either evaluation score or semantic similarity score.
 */
export function useScoreFilterAndSort<T extends ScoreLike>(items: T[]) {
  const [verdictFilter, setVerdictFilter] = useState<'All' | VerdictType>('All');
  const [sortBy, setSortBy] = useState<SortField>('evaluation');

  const filteredAndSorted = useMemo(() => {
    const filtered =
      verdictFilter === 'All' ? items : items.filter((item) => item.verdict === verdictFilter);

    return [...filtered].sort((a, b) => {
      if (sortBy === 'similarity') {
        return (b.similarity_score ?? -1) - (a.similarity_score ?? -1);
      }
      return (b.evaluation_score ?? -1) - (a.evaluation_score ?? -1);
    });
  }, [items, verdictFilter, sortBy]);

  return {
    verdictFilter,
    setVerdictFilter,
    sortBy,
    setSortBy,
    filteredAndSorted,
  };
}
