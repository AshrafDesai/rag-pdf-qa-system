# DocBot — Secure LLM Q&A Web Application

A full-stack Flask web application that lets you upload PDF and Excel files, ask questions about the documents, and get AI-generated answers with confidence scores and source citations — all running **locally** with no external API keys.

---

## Features

- 🔐 **User Authentication** — Register, login, logout (Flask-Login)
- 📤 **Document Upload** — PDF and Excel (XLS/XLSX)
- 🔍 **Adhoc Q&A** — Ask any question about your uploaded documents
- ⚡ **Batch Q&A** — Upload an Excel file with questions; process them all at once
- 📊 **Confidence Scores** — Each answer shows how confident the LLM is
- 📖 **Source Citations** — Document name and page numbers shown for each answer
- 📋 **Full History** — Paginated history of all questions and answers
- ✅ **Feedback** — Mark answers as correct or edit them

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python / Flask |
| Database | SQLite (default) or SQL Server |
| LLM | Ollama (llama3 / mistral / phi3) |
| Vector DB | ChromaDB |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) |
| PDF Parsing | PyMuPDF + pytesseract (OCR fallback) |
| Auth | Flask-Login |
| Frontend | HTML + CSS + Vanilla JS |

---

## Quick Start

### 1. Install Ollama

Download from https://ollama.com and then pull a model:

```bash
ollama pull llama3
# or: ollama pull mistral
# or: ollama pull phi3
```

Start the Ollama server (keep this running in a separate terminal):

```bash
ollama serve
```

### 2. Set Up Python Environment

```bash
cd project
python -m venv venv

# Windows
venv\Scripts\activate

# Mac/Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 3. Configure Environment

Edit `.env` to set your preferences:

```env
SECRET_KEY=change-this-to-a-random-secret
DATABASE_URL=sqlite:///llm_qa.db          # SQLite (easiest for local dev)
OLLAMA_MODEL=llama3                        # or mistral, phi3
```

**For SQL Server** (optional), change DATABASE_URL to:
```env
DATABASE_URL=mssql+pyodbc://sa:YourPassword@localhost/llm_qa_db?driver=ODBC+Driver+17+for+SQL+Server
```

### 4. Run the Application

```bash
python app.py
```

Open http://localhost:5000 in your browser.

---

## Excel File Format

Your Excel file should have a column named **`question`** (case-insensitive). Example:

| question |
|----------|
| What is the main purpose of this document? |
| Who are the key stakeholders mentioned? |
| What are the recommended action items? |

If no `question` column is found, the first column is used.

---

## Folder Structure

```
project/
├── app.py                  # Main Flask application
├── requirements.txt        # Python dependencies
├── .env                    # Configuration (edit this)
├── models/
│   ├── models.py           # SQLAlchemy database models
│   ├── parser.py           # PDF and Excel parsing
│   ├── embedder.py         # ChromaDB vector store
│   └── llm.py              # Ollama LLM integration
├── templates/              # Jinja2 HTML templates
│   ├── base.html
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── upload.html
│   ├── documents.html
│   ├── ask.html
│   ├── batch.html
│   └── history.html
├── static/
│   ├── css/style.css
│   └── js/app.js
├── uploads/                # Uploaded files stored here
└── embeddings/             # ChromaDB vector store files
```

---

## Troubleshooting

**"Error generating answer: connection refused"**
→ Ollama is not running. Start it: `ollama serve`

**"No questions found in the Excel file"**
→ Make sure your Excel has a column named `question`

**OCR not working for scanned PDFs**
→ Install Tesseract: https://github.com/UB-Mannheim/tesseract/wiki (Windows) or `apt install tesseract-ocr` (Linux)

**SQL Server connection issues**
→ Use SQLite instead: set `DATABASE_URL=sqlite:///llm_qa.db` in `.env`
