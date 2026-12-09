# VitaGraph: Setup Guide for a New Computer

This guide takes a new computer from nothing to a running VitaGraph: backend, frontend and demo data. Every step was tested on a clean clone of this repository on 2026-12-08 (Windows 11, Python 3.13.7, Node.js 24.23, npm 11.21). On that clone the backend test suite passed **881 tests** and the frontend build exited with code 0.

You can follow the steps yourself, or paste the prompt in [section 1](#1-prompt-for-an-ai-coding-assistant) into an AI coding assistant that can run terminal commands.

---

## 1. Prompt for an AI coding assistant

Copy everything inside the box and paste it into an AI coding assistant that can run commands on the computer (Claude Code, Cursor, Copilot agent mode, and similar tools).

````text
You are setting up and running the VitaGraph project on this computer. Work step by step,
run every command yourself, read every command's output, and do not continue past an error:
fix it first. Your goal is a running app with zero errors.

Repository: https://github.com/URK23CS1265/VitaGraph
Detailed guide inside the repository: SETUP.md (read it after cloning; it wins over guesses).

FACTS ABOUT THIS PROJECT (do not change them):
- Backend: Python FastAPI in "vitagraph/backend". It must run on port 8000.
- Frontend: React + Vite + TypeScript in the folder "site design" (the folder name has a SPACE;
  always quote the path). It must run on port 5173 or 5174, because the backend only allows
  those two browser origins (CORS) and the frontend calls http://127.0.0.1:8000.
- Tested versions: Python 3.13 and Node.js 24 (npm 11). Use these exact major versions.
- The app works fully OFFLINE without any AI key. Do NOT create API keys, do NOT edit .env with
  secrets, and do NOT change source code, requirements.txt or package.json to "fix" things.
- First backend install takes about 2 GB of disk (PyTorch etc.). First "Load demo" downloads a small
  embedding model (~90 MB) from Hugging Face. Internet is required for both, only the first time.

STEP 0: CHECK THE TOOLS
1. Detect the operating system. In the commands below, use the Windows form on Windows
   (PowerShell) and the macOS/Linux form elsewhere.
2. Check: git --version, node --version (must be v24.x), npm --version.
3. Check Python 3.13:
   - Windows: py -3.13 --version
   - macOS/Linux: python3.13 --version
   If Git, Node 24 or Python 3.13 is missing, install it from the official site
   (git-scm.com, nodejs.org LTS 24, python.org 3.13; on Windows tick "Add python.exe to PATH")
   or ask me to install it, then open a new terminal and re-check.
4. Supported machines: Windows x64, macOS 14+ (Apple Silicon or Intel), Linux x64/arm64 with
   glibc 2.28+. Windows on ARM is NOT supported by one pinned package; tell me if this is one.

STEP 1: CLONE
   git clone https://github.com/URK23CS1265/VitaGraph.git
   cd VitaGraph
Then read SETUP.md fully before continuing.

STEP 2: BACKEND (first terminal)
Windows (PowerShell):
   cd vitagraph/backend
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m pip install rapidocr-onnxruntime
macOS/Linux:
   cd vitagraph/backend
   python3.13 -m venv .venv
   .venv/bin/python -m pip install --upgrade pip
   .venv/bin/python -m pip install -r requirements.txt
   .venv/bin/python -m pip install rapidocr-onnxruntime
Notes:
- Always call the venv's python directly as shown. This avoids PowerShell's
  "running scripts is disabled" error from Activate.ps1.
- rapidocr-onnxruntime is the OCR engine for scanned PDFs and the Image to Text page. It is not
  in requirements.txt; install it as shown.
- Do NOT create a .env file. The defaults run offline (ALLOW_API=false).

STEP 3: START THE BACKEND (leave it running in this terminal)
Windows:     .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
macOS/Linux: .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Wait for "Application startup complete." Then, from ANOTHER terminal, check:
   Windows:     Invoke-RestMethod http://127.0.0.1:8000/api/health
   macOS/Linux: curl http://127.0.0.1:8000/api/health
Expected: status = ok, allow_api = false, ai_service = "disabled (offline mode)".

STEP 4: FRONTEND (second terminal, from the repository root)
   cd "site design"
   npm ci
   npm run build
   npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
"npm run build" must end with "built in ...". Leave the dev server running.
Messages from "npm audit" (vulnerabilities) and "npm fund" are warnings, not errors; do NOT run
"npm audit fix" (it changes dependency versions).

STEP 5: LOAD THE DEMO AND CHECK IN THE BROWSER
1. Open http://127.0.0.1:5173 in a browser.
2. On the Upload page choose "Load demo". The first time takes 10 to 60 seconds while the
   embedding model downloads. You can also check it from a terminal:
     Windows:     Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/demo/cohort
     macOS/Linux: curl -X POST http://127.0.0.1:8000/api/demo/cohort
   Expected: reports_ingested = 2 and about 74 nodes. Each call creates a new "Demo Cohort"
   persona, so run it once.
3. Open Library, Knowledge Graph, Timeline, Compare and Insights. Each must show the two
   synthetic reports without a red error message. Check the browser console for errors.

STEP 6: RUN THE TESTS (optional, about 6 minutes)
Stop nothing; the tests use their own temporary data. From vitagraph/backend:
   Windows:     .\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
   macOS/Linux: .venv/bin/python -m pytest tests -q -p no:cacheprovider
Expected: "881 passed" (one FutureWarning about "fitz" is normal).

KNOWN HARMLESS MESSAGES (not errors, do not try to fix):
- "You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN"
- "FutureWarning: The `fitz` API is deprecated"
- "[notice] A new release of pip is available"
- npm audit / npm fund summaries

IF SOMETHING FAILS:
- "port 8000 / 5173 already in use": stop the other program using that port (do not move the
  backend off 8000; the frontend expects it there).
- Browser shows network or CORS errors: the frontend must be opened on port 5173 or 5174 and the
  backend must be running on 127.0.0.1:8000.
- pip fails building a package: you are not on Python 3.13 64-bit. Recreate .venv with 3.13.
- npm ci fails: make sure you are in "site design" (quoted) and Node is v24.
- First "Load demo" fails with a download error: check the internet connection and retry.
- Read the backend terminal output for the real Python error before changing anything.

FINISH: Report to me (1) the versions you used, (2) the health check result, (3) the demo
result, (4) the build result, (5) the test result if you ran it, and (6) the two URLs:
http://127.0.0.1:5173 (app) and http://127.0.0.1:8000/docs (API).
The AI Agent page needs an AI model; that is optional and described in SETUP.md section 7.
Do not set it up unless I ask.
````

---

## 2. What you need

| Tool | Version tested | Where to get it | Check |
| --- | --- | --- | --- |
| Git | 2.51 | [git-scm.com](https://git-scm.com/downloads) | `git --version` |
| Python | **3.13** (3.13.7), 64-bit | [python.org](https://www.python.org/downloads/) | Windows: `py -3.13 --version` · macOS/Linux: `python3.13 --version` |
| Node.js | **24** (24.23) with npm 11 | [nodejs.org](https://nodejs.org/) | `node --version` |
| Disk space | about 3 GB free | | The Python packages (PyTorch and others) take about 2 GB |
| Internet | first run only | | pip, npm and the embedding model (about 90 MB) download once |

On Windows, tick **Add python.exe to PATH** in the Python installer. After installing anything, open a new terminal so it sees the new PATH.

**Supported computers.** One pinned package (`deepseek-harness-runtime-bin`) ships builds only for Windows x64, macOS 14+ (Apple Silicon and Intel) and Linux x64/arm64 with glibc 2.28 or newer. Windows on ARM is not supported.

## 3. Project layout

| Path | Contents |
| --- | --- |
| `vitagraph/backend/` | FastAPI backend, `requirements.txt`, pytest suite (`tests/`) |
| `vitagraph/sample_data/` | Synthetic demo reports used by **Load demo** and the tests |
| `site design/` | React + TypeScript + Vite frontend. The folder name contains a space: always quote it. |
| `docs/media/` | Screenshots and recordings |

Runtime data (SQLite database, vector index, uploads) is created on first start in `vitagraph/backend/data/`. That folder is in `.gitignore`.

## 4. Backend

Run from the repository root in terminal 1.

**Windows (PowerShell)**

```powershell
cd vitagraph/backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install rapidocr-onnxruntime
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**macOS / Linux**

```bash
cd vitagraph/backend
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install rapidocr-onnxruntime
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Notes:

- The commands call the virtual environment's Python directly, so you never need to activate it. This avoids the PowerShell error *running scripts is disabled on this system*.
- `rapidocr-onnxruntime` is the OCR engine. It reads scanned PDF pages and powers the **Image to Text** page. It is not listed in `requirements.txt`, so install it separately. Without it, the app still runs, but scanned pages produce no text.
- No `.env` file is needed. By default the backend runs offline (`ALLOW_API=false`) and answers with the local fallback composer.
- Wait for `Application startup complete.` and leave this terminal open.

**Health check** (in another terminal):

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

On macOS or Linux, run `curl http://127.0.0.1:8000/api/health` instead. Expected result: `status: ok`, `allow_api: false`, `ai_service: disabled (offline mode)`. The interactive API documentation is at <http://127.0.0.1:8000/docs>.

## 5. Frontend

Run from the repository root in terminal 2.

```powershell
cd "site design"
npm ci
npm run build
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

- `npm ci` installs the exact versions in `package-lock.json`. Do not use `npm install` or `npm audit fix`, because they can change versions.
- `npm run build` type-checks and builds. It must end with `built in …`.
- `npm run dev` starts the app at <http://127.0.0.1:5173>.

**Ports matter.** The frontend calls the backend at `http://127.0.0.1:8000`, and the backend accepts browser requests only from ports **5173** and **5174** (on `localhost` or `127.0.0.1`). Keep both ports as shown. To use a different backend address, set `VITE_API_URL` in `site design/.env`, for example `VITE_API_URL=http://127.0.0.1:8000`.

## 6. Load the demo and look around

1. Open <http://127.0.0.1:5173>.
2. On the **Upload** page choose **Load demo**. The first time takes 10 to 60 seconds while the embedding model `sentence-transformers/all-MiniLM-L6-v2` downloads. Later runs reuse the downloaded copy.
3. Open **Library**, **Knowledge Graph**, **Timeline**, **Compare** and **Insights**. They show two synthetic reports.

You can also load the demo from a terminal:

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/demo/cohort
```

Expected result: `reports_ingested: 2`, about 74 nodes and 150 edges. Each call creates a new demo persona, so run it once.

## 7. Optional: connect an AI model for the AI Agent

Everything above runs without an AI model. The **AI Agent** page and AI summaries need a chat-completions endpoint. Two options:

- **Local model with Ollama** (no key, no cost, data stays on the computer). Follow the steps in [README.md › Run Qwen or Gemma locally](README.md#run-qwen-or-gemma-locally).
- **Hosted API.** Open **Settings → AI connection** and enter the address, key and model name, choose **Test connection**, then **Save**. The key is stored on your computer only. Never commit a `.env` file with a real key.

Then turn on **Settings → Privacy and answers → Send retrieved passages to the AI model**.

**Without an AI model** the header shows **AI explanations off**, and the AI Agent answers only by quoting report passages that closely match the words of the question. Specific questions work, for example *What is the LDL cholesterol?* or *Which values are flagged high?*. Broad requests such as *Summarize this report* contain no test names, so they match nothing and get the answer *The uploaded reports do not contain enough information…*. This is expected offline behaviour, not an installation error. Connect a model as described above to get summaries.

Each computer needs its own AI connection. The key lives only in that computer's `vitagraph/backend/.env` (written by **Settings → AI connection**), and that file is never committed, so a fresh clone always starts with AI off.

## 8. Run the checks

From `vitagraph/backend` (about 6 minutes; the tests use a temporary data folder and do not touch your data):

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

On macOS or Linux, use `.venv/bin/python` instead. Expected result: `881 passed`.

From `site design`:

```powershell
npm run build
```

## 9. Starting again later

You do not need to reinstall. Open two terminals:

```powershell
cd vitagraph/backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd "site design"
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

To stop either one, press **Ctrl + C** in its terminal. To start with empty data, stop the backend and delete `vitagraph/backend/data/`.

## 10. Messages that are not errors

| Message | Meaning |
| --- | --- |
| `You are sending unauthenticated requests to the HF Hub` | The embedding model downloads without a Hugging Face account. This is fine. |
| `FutureWarning: The fitz API is deprecated` | A notice from the PDF library. Nothing to do. |
| `[notice] A new release of pip is available` | Optional pip update. |
| `npm audit` vulnerability summary, `npm fund` | Advisory messages from npm. Do not run `npm audit fix`. |

## 11. Troubleshooting

| Problem | Fix |
| --- | --- |
| `py` or `python3.13` not found | Install Python 3.13 and open a new terminal. On Windows, tick **Add python.exe to PATH**. |
| pip tries to compile a package and fails | The virtual environment is not on 64-bit Python 3.13. Delete `.venv` and recreate it with `py -3.13 -m venv .venv`. |
| `No matching distribution found for deepseek-harness-runtime-bin` | Your computer is not one of the supported platforms in [section 2](#2-what-you-need), for example Windows on ARM. |
| `address already in use` / port 8000 or 5173 busy | Close the program using the port. On Windows, find it with `Get-NetTCPConnection -LocalPort 8000`. Keep the backend on 8000. |
| Browser shows CORS or *failed to fetch* errors | The backend is not running, or the frontend is not on port 5173 or 5174. |
| `npm ci` fails with `ENOENT package.json` | You are not in the `site design` folder. Use `cd "site design"` with quotes. |
| **Load demo** fails the first time | The embedding model could not download. Check the internet connection and try again. |
| Scanned PDF pages come out empty | Install the OCR engine: `.\.venv\Scripts\python.exe -m pip install rapidocr-onnxruntime`, then restart the backend. |
| AI Agent says the AI service is off | This is expected without an AI model. See [section 7](#7-optional-connect-an-ai-model-for-the-ai-agent). |
| *Summarize this report* answers "The uploaded reports do not contain enough information…" on a new computer but works on another | The new computer has no AI model connected (the header shows **AI explanations off**). Offline answers only quote passages that match the question's words. Ask about a specific value, or connect a model in **Settings → AI connection** ([section 7](#7-optional-connect-an-ai-model-for-the-ai-agent)). |

VitaGraph is an educational project for organizing health-report evidence. It does not diagnose, treat or give medical advice.
