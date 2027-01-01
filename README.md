# Immigra.ai: The Visa Assistant

Plans and current status are in [docs/PROGRESS.md](docs/PROGRESS.md).

## Run locally (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --reload
```

The app runs at http://127.0.0.1:8000/health.

## Test

```powershell
.venv\Scripts\python -m pytest
```
