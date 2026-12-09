# AI Resume Screener Backend

FastAPI backend for the AI Resume Screener & Auto-Shortlisting Tool.

## Setup

1. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   # Windows PowerShell
   .\venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill in your Supabase and Gemini credentials.
4. Run the development server:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```
5. Verify health endpoint at `http://localhost:8000/health`.
