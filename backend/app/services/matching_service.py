from supabase import Client


def find_matching_active_jobs(client: Client, resume_embedding: list[float]) -> list[dict]:
    """Retrieve all active jobs with semantic similarity scores via pgvector RPC."""
    response = client.rpc(
        "match_jobs_for_resume",
        {"query_embedding": resume_embedding},
    ).execute()
    return list(response.data or [])
