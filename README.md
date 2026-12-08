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

## How the RAG pipeline works

VitaGraph uses retrieval-augmented generation (RAG) to answer questions about the active persona's reports. It retrieves relevant evidence at query time and passes that evidence to a configurable generation model.

```mermaid
flowchart LR
    PDF["PDF reports"] --> Extract["Extract text and measurements"]
    Extract --> Embed["Embed report passages"]
    Embed --> Index["Local ChromaDB index"]
    Question["User question"] --> Retrieve["Retrieve matching passages"]
    Index --> Retrieve
    Retrieve --> Generate["Generate from the evidence"]
    Generate --> Answer["Answer with source citations"]
```

1. **Ingest and preserve evidence.** VitaGraph extracts the text layer from PDFs and uses OCR for scanned pages. It stores page references and character offsets for citation review. SQLite holds report metadata and structured measurements.
2. **Embed and retrieve.** The backend uses Sentence Transformers with `all-MiniLM-L6-v2` for passage and query embeddings. ChromaDB ranks passages by cosine similarity within the active persona's data. The retriever filters the candidate passages for relevance before building the evidence set.
3. **Connect values to their source.** The NetworkX graph links reports, sections, biomarkers, and measurements. The AI Agent can look up reports, retrieve passages, read stored measurements, query graph relationships, and calculate values through five read-only tools.
4. **Stream and verify.** The FastAPI backend streams the answer through Server-Sent Events (SSE). Open a citation to inspect its report, page, and source passage. The Accuracy Test page evaluates retrieval and safety behavior on bundled synthetic reports.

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

Open [VitaGraph](http://127.0.0.1:5173) and choose **Load demo** on the Upload page. The demo runs without a generation model. The first time you ingest reports, the backend may download the embedding model.

## Run Qwen or Gemma locally

An optional small language model (SLM) can generate the answer from retrieved evidence on the same machine as VitaGraph. The generation model is configured separately from the embedding model, so switching between Qwen and Gemma requires no reindexing.

1. Install and start Ollama on the computer running the VitaGraph backend. Pull one of these local models. [Ollama for Windows](https://docs.ollama.com/windows) · [Qwen3 4B](https://ollama.com/library/qwen3:4b) · [Gemma 4 E2B](https://ollama.com/library/gemma4:e2b)

   ```powershell
   ollama pull qwen3:4b
   # Or use Gemma
   ollama pull gemma4:e2b
   ```

2. Open **Settings → AI connection** and enter these values.

   | Setting | Value |
   | --- | --- |
   | Address | `http://127.0.0.1:11434/v1` |
   | Model name | `qwen3:4b` or `gemma4:e2b`, matching the tag you pulled |
   | API key | `ollama-local` |
   | Request format | **Chat** |

   VitaGraph requires a nonempty key of at least eight characters. Local Ollama ignores the example value `ollama-local`. [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility#local-server-usage)

3. Choose **Test connection**, then **Save**. In **Settings → Privacy and answers**, set **Send retrieved passages to the AI model** to **On** so the Agent can call the configured model.
4. In **AI Agent**, try “What hemoglobin values appear in my demo reports?” and open a citation. This checks evidence retrieval, tool calls, and streaming in addition to the connection check.

With the loopback address above and a downloaded local model tag, generation runs in Ollama on your machine. Privacy Shield masking applies to **Responses** format. The **Chat** example sends passages to the local Ollama process without that masking.

## Project layout

| Path | Contents |
| --- | --- |
| [`site design/`](site%20design/) | React and TypeScript frontend |
| [`vitagraph/backend/`](vitagraph/backend/) | FastAPI backend and pytest suite |
| [`vitagraph/sample_data/`](vitagraph/sample_data/) | Synthetic reports and benchmark questions |
| [`docs/media/`](docs/media/) | Screenshots and demo recording |

Run `npm run build` from `site design/` to verify the frontend. Run `.\.venv\Scripts\python.exe -m pytest tests -q` from `vitagraph/backend/` to test the backend.
