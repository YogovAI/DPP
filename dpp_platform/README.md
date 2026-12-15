# DPP
Data Payload Processing Engine

## Frontend

The React UI is in `frontend/`. It includes screens for Data Definitions,
Extraction, Transformation, Loading, Streaming, Validation, and Reporting.
The UI currently uses sample data; connect it to the backend as API endpoints
are implemented.

Requirements: Node.js 20.19+ or 22.12+ and npm.

```bash
cd /home/yogesh/Documents/AI_Engineer/6_AIEngineering_Projects/DPP/dpp_platform/frontend
npm install
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`). To make
a production build, run `npm run build`; preview it locally with `npm run preview`.

## Backend API and database

The Data Definitions screen loads existing definition names from PostgreSQL for
file replacement. **New definition** opens a vertical form for the name, type,
conditional flat file format, and initial upload. Files are stored under
`DPP/flat_files/` with a definition-specific prefix; replacing a file for an
existing definition overwrites that definition's current file. File contents and metadata are also stored in the
`data_definition_files` table. The API creates its tables in PostgreSQL on startup. The RDS
connection settings are read from `dpp_platform/.env`; `DB_NAME` defaults to
`postgres` because the supplied connection details did not specify a database name.

Start the backend in a terminal:

```bash
cd /home/yogesh/Documents/AI_Engineer/6_AIEngineering_Projects/DPP/dpp_platform
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Start the frontend in a second terminal using the frontend commands above. Vite
proxies `/api` requests to the backend on port `8000`.

## Git Commands

git init
git add .
git status
git commit -m "some messages"

Replace the URL with your actual GitHub repository URL :
git remote add origin https://github.com/YogovAI/DPP.git

If origin already exists:
git remote set-url origin https://github.com/YogovAI/DPP.git

git push origin main
