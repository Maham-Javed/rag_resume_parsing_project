from supabase import Client

RESUMES_BUCKET = "resumes"


def upload_resume_pdf(client: Client, storage_path: str, pdf_bytes: bytes) -> None:
    """Upload PDF bytes into the private Supabase Storage resumes bucket."""
    client.storage.from_(RESUMES_BUCKET).upload(
        path=storage_path,
        file=pdf_bytes,
        file_options={"content-type": "application/pdf"},
    )


def download_resume_pdf(client: Client, storage_path: str) -> bytes:
    """Download raw PDF bytes from the private Supabase Storage resumes bucket."""
    return client.storage.from_(RESUMES_BUCKET).download(storage_path)


def delete_resume_pdf(client: Client, storage_path: str) -> None:
    """Remove a PDF object from the private Supabase Storage resumes bucket."""
    client.storage.from_(RESUMES_BUCKET).remove([storage_path])
