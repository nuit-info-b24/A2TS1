# Factis

Factis is a React/Vite frontend with a FastAPI backend.

## Run locally on Windows

Open two PowerShell terminals from the project folder.

In the first terminal, start the backend:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn main:app --reload
```

Add your `GROQ_API_KEY` and `TAVILY_API_KEY` to `backend/.env` before using
the analysis endpoint. The backend health check is available at
`http://127.0.0.1:8000/health`.

In the second terminal, start the frontend:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`).

## Deployment configuration

Deploy the backend and frontend as separate services. Start the backend with
`uvicorn main:app --host 0.0.0.0 --port $PORT` from the `backend` directory.
Set `GROQ_API_KEY`, `TAVILY_API_KEY`, and `FRONTEND_ORIGINS` in the backend
service environment. `FRONTEND_ORIGINS` is a comma-separated list of allowed
frontend origins. Set `VITE_API_URL` in the frontend build environment to the
backend's base URL (without `/compare`); the frontend appends that endpoint.
