# VitaGraph

VitaGraph is a final-year B.Tech Computer Science and Engineering project for exploring longitudinal health reports. It extracts lab measurements, links them to the original evidence, and organizes them in an interactive knowledge graph.

## Demo

| Upload and ingestion | Knowledge graph | Measurement timeline |
| --- | --- | --- |
| ![VitaGraph upload screen](docs/media/upload-and-ingestion.png) | ![VitaGraph knowledge graph](docs/media/knowledge-graph.png) | ![VitaGraph measurement timeline](docs/media/timeline.png) |

- [Report ingestion walkthrough](site%20design/public/assets/stages/process.mp4)
- [Knowledge graph demo](docs/media/knowledge-graph.mp4)

The screenshots and recordings use synthetic reports.

## Features

- Upload PDF reports and review extracted lab values alongside their original source passages.
- Follow measurements over time and compare reports side by side.
- Explore relationships between reports, sections, biomarkers, and measurements.
- Ask questions and trace cited answers back to report evidence.
- Extract text from images and PDFs, review privacy masking, and test retrieval on synthetic reports.

VitaGraph is intended for education and evidence organization.

## Run locally

Use Python 3.13 and Node.js 24. Start the backend and frontend in separate PowerShell terminals from the repository root.

**Backend**

```powershell
cd vitagraph/backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Frontend**

```powershell
cd "site design"
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [VitaGraph](http://127.0.0.1:5173) and choose **Load demo** on the Upload page. The demo runs without a model API key. External answer generation can be configured in **Settings → AI connection**.

## Project layout

| Path | Contents |
| --- | --- |
| [`site design/`](site%20design/) | React and TypeScript frontend |
| [`vitagraph/backend/`](vitagraph/backend/) | FastAPI backend and pytest suite |
| [`vitagraph/sample_data/`](vitagraph/sample_data/) | Synthetic reports and benchmark questions |
| [`docs/media/`](docs/media/) | Screenshots and demo recording |

Run `npm run build` from `site design/` to verify the frontend. Run `.\.venv\Scripts\python.exe -m pytest tests -q` from `vitagraph/backend/` to test the backend.
