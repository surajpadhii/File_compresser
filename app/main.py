import os
import shutil
import hashlib
from fastapi import FastAPI, UploadFile, File, Header, HTTPException, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .database import get_db_conn
from .api_keys import validate_key, generate_api_key, list_keys_db, revoke_key_db
from .processor.pdf import extract_pdf
from .processor.docx import extract_docx
from .formatter import to_markdown

app = FastAPI(
    title="Doc2MD API",
    description="Production-grade document to Markdown API with deterministic SHA256 caching",
    version="1.1.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

from typing import Optional

# --- Hash & Cache Helper Functions ---

def calculate_sha256(content: bytes) -> str:
    """
    Computes the SHA-256 hash of file content.
    """
    return hashlib.sha256(content).hexdigest()

def check_cache(file_hash: str) -> Optional[str]:
    """
    Queries SQLite to retrieve cached markdown for the file hash.
    """
    conn = get_db_conn()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT markdown FROM conversions WHERE file_hash=?", (file_hash,))
        row = cursor.fetchone()
        return row[0] if row else None
    finally:
        conn.close()

def save_cache(file_hash: str, markdown: str, filename: str):
    """
    Saves a newly generated conversion result to the SQLite cache table.
    """
    conn = get_db_conn()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT OR IGNORE INTO conversions (file_hash, markdown, filename) VALUES (?, ?, ?)",
            (file_hash, markdown, filename)
        )
        conn.commit()
    finally:
        conn.close()

# --- Core API Endpoints ---

@app.post("/convert")
async def convert(file: UploadFile = File(...), x_api_key: str = Header(None)):
    """
    Converts uploaded PDF or DOCX file to Markdown.
    Guarantees deterministic outputs using SHA256 caching.
    """
    # 1. AUTH CHECK
    if not x_api_key or not validate_key(x_api_key):
        raise HTTPException(status_code=401, detail="Invalid API Key")

    # Read content to generate hash
    content = await file.read()
    file_hash = calculate_sha256(content)

    # 2. CHECK CACHE FOR DETERMINISTIC LOOKUP
    cached_markdown = check_cache(file_hash)
    if cached_markdown is not None:
        return {
            "status": "success",
            "hash": file_hash,
            "markdown": cached_markdown
        }

    # 3. SAVE TEMP FILE
    file_path = f"{UPLOAD_DIR}/{file.filename}"
    try:
        with open(file_path, "wb") as buffer:
            buffer.write(content)

        _, ext = os.path.splitext(file.filename.lower())
        
        # 4. ROUTE PROCESSORS
        if ext == ".pdf":
            raw_text = extract_pdf(file_path)
        elif ext == ".docx":
            raw_text = extract_docx(file_path)
        else:
            raise HTTPException(
                status_code=400, 
                detail="Unsupported extension. Only PDF and DOCX files are supported."
            )

        # 5. FORMAT
        markdown = to_markdown(raw_text)

        # 6. CACHE RESULT
        save_cache(file_hash, markdown, file.filename)

        return {
            "status": "success",
            "hash": file_hash,
            "markdown": markdown
        }

    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Conversion failed: {str(e)}")
    finally:
        # Cleanup
        if os.path.exists(file_path):
            os.remove(file_path)

# --- API Keys Management ---

@app.post("/api/keys")
def create_key():
    key = generate_api_key()
    return {"key": key}

@app.get("/api/keys")
def list_keys():
    keys = list_keys_db()
    return [
        {
            "id": k[0],
            "key": k[1],
            "requests": k[2],
            "limit": k[3]
        }
        for k in keys
    ]

@app.delete("/api/keys/{key_id}")
def revoke_key(key_id: int):
    revoke_key_db(key_id)
    return {"message": "Key successfully deleted"}

# --- Premium Frontend Dashboard HTML ---

dashboard_html = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Doc2MD - Document Converter</title>
    <!-- Outfit Google Font -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&family=Fira+Code:wght@400;500&display=swap" rel="stylesheet">
    <!-- Lucide Icons -->
    <script src="https://unpkg.com/lucide@latest"></script>
    <!-- Marked.js Markdown Parser -->
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
    <style>
        :root {
            --bg-primary: #0b0b0f;
            --bg-secondary: #13131c;
            --bg-tertiary: #1b1b26;
            --accent-primary: #6366f1;
            --accent-secondary: #a855f7;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --text-tertiary: #64748b;
            --border-color: #242436;
            --border-highlight: #3b3b54;
            --success-color: #10b981;
            --danger-color: #ef4444;
            --transition-speed: 0.3s;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: 'Outfit', sans-serif;
            background-color: var(--bg-primary);
            color: var(--text-primary);
            overflow-x: hidden;
            display: flex;
            min-height: 100vh;
        }

        aside {
            width: 260px;
            background-color: var(--bg-secondary);
            border-right: 1px solid var(--border-color);
            display: flex;
            flex-direction: column;
            padding: 24px;
            position: fixed;
            height: 100vh;
            z-index: 10;
        }

        main {
            margin-left: 260px;
            flex: 1;
            padding: 40px;
            max-width: 1300px;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
        }

        .logo-container {
            display: flex;
            align-items: center;
            gap: 12px;
            margin-bottom: 40px;
        }

        .logo-icon {
            background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary));
            width: 40px;
            height: 40px;
            border-radius: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            box-shadow: 0 4px 15px rgba(99, 102, 241, 0.4);
        }

        .logo-title {
            font-size: 22px;
            font-weight: 700;
            letter-spacing: -0.5px;
            background: linear-gradient(to right, #ffffff, #a855f7);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        nav {
            display: flex;
            flex-direction: column;
            gap: 8px;
            flex: 1;
        }

        .nav-item {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 12px 16px;
            color: var(--text-secondary);
            border-radius: 10px;
            text-decoration: none;
            font-weight: 500;
            cursor: pointer;
            transition: all var(--transition-speed) ease;
        }

        .nav-item:hover {
            color: var(--text-primary);
            background-color: rgba(255, 255, 255, 0.03);
        }

        .nav-item.active {
            color: var(--text-primary);
            background: linear-gradient(90deg, rgba(99, 102, 241, 0.15) 0%, rgba(168, 85, 247, 0.05) 100%);
            border-left: 3px solid var(--accent-primary);
            padding-left: 13px;
        }

        .sidebar-footer {
            color: var(--text-tertiary);
            font-size: 13px;
            text-align: center;
            border-top: 1px solid var(--border-color);
            padding-top: 20px;
        }

        .page {
            display: none;
            animation: fadeIn 0.4s ease;
        }

        .page.active {
            display: block;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }

        header {
            margin-bottom: 30px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .header-title {
            font-size: 28px;
            font-weight: 600;
            letter-spacing: -0.5px;
        }

        .header-subtitle {
            color: var(--text-secondary);
            font-size: 15px;
            margin-top: 4px;
        }

        .card {
            background-color: var(--bg-secondary);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 24px;
            margin-bottom: 24px;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.2);
        }

        .converter-container {
            display: grid;
            grid-template-columns: 1.1fr 1.9fr;
            gap: 24px;
            align-items: start;
        }

        .dropzone-area {
            border: 2px dashed var(--border-color);
            border-radius: 16px;
            padding: 40px 20px;
            text-align: center;
            cursor: pointer;
            transition: all var(--transition-speed) ease;
            background-color: rgba(255, 255, 255, 0.01);
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 16px;
        }

        .dropzone-area:hover, .dropzone-area.dragover {
            border-color: var(--accent-primary);
            background-color: rgba(99, 102, 241, 0.03);
        }

        .dropzone-icon {
            width: 56px;
            height: 56px;
            border-radius: 50%;
            background-color: var(--bg-tertiary);
            display: flex;
            align-items: center;
            justify-content: center;
            color: var(--accent-primary);
        }

        .file-input {
            display: none;
        }

        .dropzone-text h3 {
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 6px;
        }

        .dropzone-text p {
            color: var(--text-tertiary);
            font-size: 13px;
        }

        .key-config-container {
            display: flex;
            flex-direction: column;
            gap: 8px;
            margin-bottom: 16px;
        }

        .key-config-label {
            font-size: 13px;
            font-weight: 600;
            color: var(--text-secondary);
        }

        .selected-file-card {
            background-color: var(--bg-tertiary);
            border-radius: 12px;
            padding: 16px;
            display: flex;
            align-items: center;
            gap: 14px;
            width: 100%;
            margin-top: 10px;
            border: 1px solid var(--border-color);
        }

        .file-icon {
            color: var(--accent-primary);
        }

        .file-meta {
            flex: 1;
            overflow: hidden;
        }

        .file-name {
            font-size: 14px;
            font-weight: 500;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        .remove-file-btn {
            background: none;
            border: none;
            color: var(--text-tertiary);
            cursor: pointer;
            padding: 4px;
            border-radius: 50%;
        }

        .remove-file-btn:hover {
            color: var(--danger-color);
            background-color: rgba(239, 68, 68, 0.1);
        }

        .btn {
            background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary));
            color: white;
            border: none;
            padding: 14px 24px;
            border-radius: 12px;
            font-weight: 600;
            font-size: 15px;
            cursor: pointer;
            transition: all var(--transition-speed) ease;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            width: 100%;
        }

        .btn:hover {
            opacity: 0.95;
            transform: translateY(-1px);
        }

        .btn:disabled {
            background: var(--bg-tertiary);
            color: var(--text-tertiary);
            cursor: not-allowed;
            transform: none;
            box-shadow: none;
        }

        .btn-outline {
            background: none;
            border: 1px solid var(--border-color);
            color: var(--text-primary);
        }

        .btn-outline:hover {
            background-color: var(--border-color);
        }

        .preview-tab-header {
            display: flex;
            border-bottom: 1px solid var(--border-color);
            margin-bottom: 16px;
            gap: 20px;
        }

        .tab-btn {
            background: none;
            border: none;
            color: var(--text-secondary);
            font-weight: 600;
            font-size: 15px;
            padding: 12px 4px;
            cursor: pointer;
            position: relative;
        }

        .tab-btn.active {
            color: var(--text-primary);
        }

        .tab-btn.active::after {
            content: '';
            position: absolute;
            bottom: -1px;
            left: 0;
            width: 100%;
            height: 2px;
            background: linear-gradient(90deg, var(--accent-primary), var(--accent-secondary));
        }

        .tab-content {
            display: none;
        }

        .tab-content.active {
            display: block;
        }

        .preview-actions {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
        }

        .hash-badge {
            font-family: 'Fira Code', monospace;
            background-color: rgba(255, 255, 255, 0.05);
            border: 1px solid var(--border-color);
            padding: 6px 12px;
            border-radius: 8px;
            font-size: 11px;
            color: var(--text-secondary);
            max-width: 280px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        .action-icon-btn {
            background-color: var(--bg-tertiary);
            border: 1px solid var(--border-color);
            color: var(--text-secondary);
            padding: 8px 16px;
            border-radius: 8px;
            cursor: pointer;
            font-size: 13px;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .action-icon-btn:hover {
            color: var(--text-primary);
        }

        .markdown-textarea {
            width: 100%;
            height: 500px;
            background-color: var(--bg-tertiary);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            color: #d1d5db;
            font-family: 'Fira Code', monospace;
            font-size: 14px;
            padding: 18px;
            resize: none;
            outline: none;
            line-height: 1.6;
        }

        .html-preview-container {
            width: 100%;
            height: 500px;
            background-color: var(--bg-tertiary);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            padding: 24px;
            overflow-y: auto;
            color: #e2e8f0;
            line-height: 1.7;
        }

        .html-preview-container h1, .html-preview-container h2, .html-preview-container h3 {
            margin-top: 24px;
            margin-bottom: 12px;
            font-weight: 600;
            color: white;
        }
        .html-preview-container h1 { font-size: 24px; border-bottom: 1px solid var(--border-color); padding-bottom: 8px; }
        .html-preview-container h2 { font-size: 20px; }
        .html-preview-container p { margin-bottom: 16px; }
        .html-preview-container ul { margin-bottom: 16px; padding-left: 20px; }
        .html-preview-container li { margin-bottom: 6px; }

        .preview-pane-card {
            position: relative;
        }

        .loader-overlay {
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(19, 19, 28, 0.85);
            backdrop-filter: blur(4px);
            z-index: 5;
            border-radius: 16px;
            display: none;
            align-items: center;
            justify-content: center;
            flex-direction: column;
            gap: 16px;
        }

        .loader-overlay.active {
            display: flex;
        }

        .spinner {
            width: 48px;
            height: 48px;
            border: 4px solid rgba(99, 102, 241, 0.1);
            border-radius: 50%;
            border-top-color: var(--accent-primary);
            border-bottom-color: var(--accent-secondary);
            animation: spin 1.2s linear infinite;
        }

        @keyframes spin {
            to { transform: rotate(360deg); }
        }

        .data-table-container {
            overflow-x: auto;
        }

        table.dashboard-table {
            width: 100%;
            border-collapse: collapse;
            text-align: left;
        }

        table.dashboard-table th {
            color: var(--text-secondary);
            font-size: 13px;
            font-weight: 600;
            text-transform: uppercase;
            padding: 16px 20px;
            border-bottom: 1px solid var(--border-color);
        }

        table.dashboard-table td {
            padding: 18px 20px;
            border-bottom: 1px solid var(--border-color);
            font-size: 14px;
        }

        table.dashboard-table tr:last-child td {
            border-bottom: none;
        }

        .form-control {
            width: 100%;
            background-color: var(--bg-tertiary);
            border: 1px solid var(--border-color);
            padding: 12px 16px;
            border-radius: 10px;
            color: white;
            font-family: inherit;
            font-size: 14px;
            outline: none;
        }

        .alert-box {
            background-color: rgba(99, 102, 241, 0.08);
            border: 1px solid rgba(99, 102, 241, 0.2);
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 24px;
            display: none;
        }

        .alert-box.active {
            display: block;
            animation: slideDown 0.3s ease;
        }

        @keyframes slideDown {
            from { transform: translateY(-10px); opacity: 0; }
            to { transform: translateY(0); opacity: 1; }
        }

        .alert-title {
            font-size: 16px;
            font-weight: 600;
            display: flex;
            align-items: center;
            gap: 8px;
            margin-bottom: 8px;
        }

        .key-reveal-container {
            display: flex;
            gap: 12px;
            margin-top: 12px;
        }

        .key-text-box {
            flex: 1;
            background-color: rgba(0, 0, 0, 0.3);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 10px 14px;
            font-family: 'Fira Code', monospace;
            font-size: 14px;
            color: var(--success-color);
            font-weight: 500;
            word-break: break-all;
        }

        .code-snippet-box {
            background-color: rgba(0, 0, 0, 0.25);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            padding: 20px;
            font-family: 'Fira Code', monospace;
            font-size: 13px;
            color: #cbd5e1;
            overflow-x: auto;
            line-height: 1.5;
        }

        .code-snippet-header {
            display: flex;
            justify-content: space-between;
            color: var(--text-tertiary);
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            margin-bottom: 12px;
            font-family: 'Outfit', sans-serif;
            font-weight: 600;
        }

        .code-snippet-copy {
            background: none;
            border: none;
            color: var(--text-secondary);
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 4px;
        }

        .code-snippet-copy:hover {
            color: var(--text-primary);
        }

        .empty-state {
            text-align: center;
            padding: 40px;
            color: var(--text-secondary);
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 12px;
        }
        
        .badge {
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 500;
        }
        .badge-success {
            background-color: rgba(16, 185, 129, 0.1);
            color: var(--success-color);
        }
    </style>
</head>
<body>

    <!-- Sidebar Navigation -->
    <aside>
        <div class="logo-container">
            <div class="logo-icon">
                <i data-lucide="file-text" style="width: 20px; height: 20px;"></i>
            </div>
            <div class="logo-title">Doc2MD API</div>
        </div>

        <nav>
            <a class="nav-item active" id="nav-playground" onclick="switchTab('playground')">
                <i data-lucide="play-circle" style="width: 18px; height: 18px;"></i>
                Playground
            </a>
            <a class="nav-item" id="nav-keys" onclick="switchTab('keys')">
                <i data-lucide="key-round" style="width: 18px; height: 18px;"></i>
                API Keys (SQLite)
            </a>
        </nav>

        <div class="sidebar-footer">
            <p>Doc2MD Service v1.2.0</p>
        </div>
    </aside>

    <!-- Main Content Area -->
    <main>
        
        <!-- Tab 1: Playground -->
        <section id="playground-page" class="page active">
            <header>
                <div>
                    <h1 class="header-title">Document Converter Playground</h1>
                    <p class="header-subtitle">Test parsing engine on PDF / DOCX documents using your API key.</p>
                </div>
            </header>

            <div class="converter-container">
                <!-- Left Panel: Uploader -->
                <div style="display: flex; flex-direction: column; gap: 24px;">
                    <div class="card">
                        <h2 style="font-size: 18px; font-weight: 600; margin-bottom: 16px;">Upload Document</h2>
                        
                        <div class="key-config-container">
                            <span class="key-config-label">x-api-key Authentication Header:</span>
                            <input type="text" id="playground-api-key" class="form-control" placeholder="doc_xxx (Paste or generate on API Keys page)">
                        </div>

                        <div class="dropzone-area" id="dropzone" onclick="document.getElementById('file-input').click()">
                            <div class="dropzone-icon">
                                <i data-lucide="upload-cloud" style="width: 28px; height: 28px;"></i>
                            </div>
                            <div class="dropzone-text">
                                <h3>Choose a file or drag it here</h3>
                                <p>PDF or DOCX Documents (Max 25MB)</p>
                            </div>
                            <input type="file" id="file-input" class="file-input" accept=".pdf,.docx">
                        </div>

                        <div id="file-details-container"></div>

                        <div style="margin-top: 20px;">
                            <button id="convert-btn" class="btn" disabled onclick="triggerConversion()">
                                <i data-lucide="sparkles" style="width: 18px; height: 18px;"></i>
                                Convert to Markdown
                            </button>
                        </div>
                    </div>

                    <div class="card">
                        <h2 style="font-size: 16px; font-weight: 600; margin-bottom: 12px;">cURL API Test Example</h2>
                        <div class="code-snippet-box">
                            <div class="code-snippet-header">
                                <span>Terminal Shell</span>
                                <button class="code-snippet-copy" onclick="copyCurlSnippet()">
                                    <i data-lucide="copy" style="width: 12px; height: 12px;"></i> Copy
                                </button>
                            </div>
                            <pre style="white-space: pre-wrap; font-family: inherit; font-size: inherit; color: inherit;" id="curl-snippet">curl -X POST "http://127.0.0.1:8000/convert" \\
  -H "x-api-key: doc_your_api_key_here" \\
  -F "file=@sample.pdf"</pre>
                        </div>
                    </div>
                </div>

                <!-- Right Panel: Conversion Results -->
                <div class="card preview-pane-card" style="margin-bottom: 0;">
                    <div class="loader-overlay" id="loader">
                        <div class="spinner"></div>
                        <p style="font-weight: 500; font-size: 15px; color: var(--text-primary);">Parsing file structure...</p>
                        <p style="font-size: 13px; color: var(--text-secondary);">Calculating SHA-256 and checking cache database</p>
                    </div>

                    <div class="preview-tab-header">
                        <button class="tab-btn active" id="btn-tab-preview" onclick="switchPreviewTab('preview')">Live Render</button>
                        <button class="tab-btn" id="btn-tab-raw" onclick="switchPreviewTab('raw')">Raw Markdown</button>
                    </div>

                    <!-- Rendered HTML Content -->
                    <div id="tab-preview-content" class="tab-content active">
                        <div class="preview-actions">
                            <div class="hash-badge" id="preview-hash-badge" style="visibility: hidden;">SHA256: -</div>
                            <button class="action-icon-btn" onclick="copyMarkdownText()">
                                <i data-lucide="copy" style="width: 14px; height: 14px;"></i> Copy Markdown
                            </button>
                        </div>
                        <div class="html-preview-container" id="html-preview">
                            <div class="empty-state">
                                <i data-lucide="file-code-2" class="empty-state-icon" style="width: 48px; height: 48px;"></i>
                                <h3>No document converted yet</h3>
                                <p>Set your API key, select a PDF/DOCX, and click "Convert to Markdown" to preview your results.</p>
                            </div>
                        </div>
                    </div>

                    <!-- Raw Text Area -->
                    <div id="tab-raw-content" class="tab-content">
                        <div class="preview-actions">
                            <div class="hash-badge" id="raw-hash-badge" style="visibility: hidden;">SHA256: -</div>
                            <button class="action-icon-btn" onclick="copyMarkdownText()">
                                <i data-lucide="copy" style="width: 14px; height: 14px;"></i> Copy
                            </button>
                        </div>
                        <textarea class="markdown-textarea" id="raw-markdown" readonly placeholder="# Parsed result will appear here..."></textarea>
                    </div>
                </div>
            </div>
        </section>

        <!-- Tab 2: API Keys -->
        <section id="keys-page" class="page">
            <header>
                <div>
                    <h1 class="header-title">API Keys Configuration</h1>
                    <p class="header-subtitle">Create and revoke API keys stored in SQLite.</p>
                </div>
            </header>

            <div class="alert-box" id="key-reveal-alert">
                <div class="alert-title" style="color: var(--success-color);">
                    <i data-lucide="check-circle" style="width: 18px; height: 18px;"></i>
                    API Key Created
                </div>
                <p style="font-size: 14px; color: var(--text-secondary); margin-bottom: 12px;">
                    Make sure to copy this key now. It is saved in SQLite and will be used as the headers for validation.
                </p>
                <div class="key-reveal-container">
                    <div class="key-text-box" id="generated-key-box">doc_...</div>
                    <button class="btn" style="width: auto; padding: 10px 20px; font-size: 13px;" onclick="copyGeneratedKey()">
                        <i data-lucide="copy" style="width: 14px; height: 14px;"></i> Copy Key
                    </button>
                    <button class="btn btn-outline" style="width: auto; padding: 10px 20px; font-size: 13px;" onclick="dismissKeyAlert()">
                        Dismiss
                    </button>
                </div>
            </div>

            <div class="card">
                <h2 style="font-size: 18px; font-weight: 600; margin-bottom: 16px;">Generate New API Key</h2>
                <p style="font-size: 14px; color: var(--text-secondary); margin-bottom: 16px;">Click the button below to insert a new token into SQLite.</p>
                <button class="btn" style="width: auto;" onclick="triggerKeyCreation()">
                    <i data-lucide="plus" style="width: 18px; height: 18px;"></i>
                    Generate API Key
                </button>
            </div>

            <div class="card">
                <h2 style="font-size: 18px; font-weight: 600; margin-bottom: 16px;">Active API Keys (SQLite Table)</h2>
                <div class="data-table-container">
                    <table class="dashboard-table">
                        <thead>
                            <tr>
                                <th>API Key token</th>
                                <th>Requests Processed</th>
                                <th>API Limit</th>
                                <th>Status</th>
                                <th style="text-align: right;">Action</th>
                            </tr>
                        </thead>
                        <tbody id="keys-table-body">
                            <!-- Injected dynamically -->
                        </tbody>
                    </table>
                </div>
            </div>
        </section>

    </main>

    <script>
        let selectedFile = null;
        let activeTab = 'playground';
        let activePreviewTab = 'preview';
        let latestConvertedMarkdown = '';

        window.addEventListener('DOMContentLoaded', () => {
            lucide.createIcons();
            setupDragAndDrop();
            
            const savedKey = localStorage.getItem('d2m_last_key');
            if (savedKey) {
                document.getElementById('playground-api-key').value = savedKey;
            }

            document.getElementById('playground-api-key').addEventListener('input', (e) => {
                const key = e.target.value.trim() || 'YOUR_API_KEY';
                document.getElementById('curl-snippet').innerText = `curl -X POST "http://127.0.0.1:8000/convert" \\\\
  -H "x-api-key: ${key}" \\\\
  -F "file=@sample.pdf"`;
                localStorage.setItem('d2m_last_key', e.target.value.trim());
            });
            
            loadKeys();
        });

        function switchTab(tabId) {
            document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
            document.querySelectorAll('.nav-item').forEach(item => item.classList.remove('active'));

            const targetPage = document.getElementById(`${tabId}-page`);
            if (targetPage) targetPage.classList.add('active');

            document.getElementById(`nav-${tabId}`).classList.add('active');
            activeTab = tabId;

            if (tabId === 'keys') {
                loadKeys();
            }
        }

        function switchPreviewTab(previewType) {
            document.getElementById('btn-tab-preview').classList.remove('active');
            document.getElementById('btn-tab-raw').classList.remove('active');
            document.getElementById('tab-preview-content').classList.remove('active');
            document.getElementById('tab-raw-content').classList.remove('active');

            if (previewType === 'preview') {
                document.getElementById('btn-tab-preview').classList.add('active');
                document.getElementById('tab-preview-content').classList.add('active');
            } else {
                document.getElementById('btn-tab-raw').classList.add('active');
                document.getElementById('tab-raw-content').classList.add('active');
            }
            activePreviewTab = previewType;
        }

        function setupDragAndDrop() {
            const dropzone = document.getElementById('dropzone');
            const fileInput = document.getElementById('file-input');

            fileInput.addEventListener('change', (e) => {
                if (e.target.files.length > 0) {
                    handleFileSelection(e.target.files[0]);
                }
            });

            dropzone.addEventListener('dragover', (e) => {
                e.preventDefault();
                dropzone.classList.add('dragover');
            });

            dropzone.addEventListener('dragleave', () => {
                dropzone.classList.remove('dragover');
            });

            dropzone.addEventListener('drop', (e) => {
                e.preventDefault();
                dropzone.classList.remove('dragover');
                if (e.dataTransfer.files.length > 0) {
                    handleFileSelection(e.dataTransfer.files[0]);
                }
            });
        }

        function handleFileSelection(file) {
            selectedFile = file;
            const container = document.getElementById('file-details-container');
            container.innerHTML = `
                <div class="selected-file-card">
                    <i data-lucide="file" class="file-icon" style="width: 24px; height: 24px;"></i>
                    <div class="file-meta">
                        <div class="file-name" title="${file.name}">${file.name}</div>
                    </div>
                    <button class="remove-file-btn" onclick="clearSelectedFile(event)">
                        <i data-lucide="x" style="width: 16px; height: 16px;"></i>
                    </button>
                </div>
            `;
            document.getElementById('convert-btn').disabled = false;
            lucide.createIcons();
        }

        function clearSelectedFile(e) {
            if (e) e.stopPropagation();
            selectedFile = null;
            document.getElementById('file-details-container').innerHTML = '';
            document.getElementById('file-input').value = '';
            document.getElementById('convert-btn').disabled = true;
        }

        async function triggerConversion() {
            if (!selectedFile) return;

            const apiKey = document.getElementById('playground-api-key').value.trim();
            if (!apiKey) {
                alert('Please enter an API Key in the field above or generate one on the API Keys page.');
                return;
            }

            const loader = document.getElementById('loader');
            loader.classList.add('active');

            const formData = new FormData();
            formData.append('file', selectedFile);

            try {
                const response = await fetch('/convert', {
                    method: 'POST',
                    headers: {
                        'x-api-key': apiKey
                    },
                    body: formData
                });

                if (!response.ok) {
                    const err = await response.json();
                    throw new Error(err.detail || 'HTTP Request failed');
                }

                const data = await response.json();
                latestConvertedMarkdown = data.markdown;

                // Update hash badges
                const hashText = `SHA256: ${data.hash.substring(0, 16)}...`;
                const fullHashText = `SHA256: ${data.hash}`;
                
                document.getElementById('preview-hash-badge').innerText = hashText;
                document.getElementById('preview-hash-badge').title = fullHashText;
                document.getElementById('preview-hash-badge').style.visibility = 'visible';
                
                document.getElementById('raw-hash-badge').innerText = hashText;
                document.getElementById('raw-hash-badge').title = fullHashText;
                document.getElementById('raw-hash-badge').style.visibility = 'visible';

                // Render content
                document.getElementById('raw-markdown').value = latestConvertedMarkdown;
                document.getElementById('html-preview').innerHTML = marked.parse(latestConvertedMarkdown);

            } catch (err) {
                console.error(err);
                document.getElementById('raw-markdown').value = `Error: ${err.message}`;
                document.getElementById('html-preview').innerHTML = `
                    <div style="background: rgba(239,68,68,0.1); border: 1px solid var(--danger-color); padding: 16px; border-radius: 8px; color: var(--danger-color);">
                        <strong>Conversion Failed:</strong> ${err.message}<br><br>
                        <em>Make sure you are passing a valid active API key from SQLite in the header.</em>
                    </div>
                `;
            } finally {
                loader.classList.remove('active');
            }
        }

        function copyMarkdownText() {
            if (!latestConvertedMarkdown) return;
            navigator.clipboard.writeText(latestConvertedMarkdown);
            alert('Markdown output copied to clipboard!');
        }

        function copyCurlSnippet() {
            const code = document.getElementById('curl-snippet').innerText;
            navigator.clipboard.writeText(code);
            alert('cURL command copied!');
        }

        async function loadKeys() {
            const tableBody = document.getElementById('keys-table-body');
            tableBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--text-tertiary);">Loading keys from SQLite...</td></tr>`;

            try {
                const res = await fetch('/api/keys');
                const data = await res.json();

                if (data.length === 0) {
                    tableBody.innerHTML = `
                        <tr>
                            <td colspan="5" style="text-align: center; padding: 30px;">
                                <div class="empty-state">
                                    <i data-lucide="key" style="width: 32px; height: 32px; color: var(--text-tertiary);"></i>
                                    <p>No keys in SQLite. Click "Generate API Key" above to create one.</p>
                                </div>
                            </td>
                        </tr>
                    `;
                    lucide.createIcons();
                    return;
                }

                tableBody.innerHTML = data.map(k => {
                    return `
                        <tr>
                            <td><code style="font-family: 'Fira Code', monospace; background: rgba(0,0,0,0.2); padding: 3px 6px; border-radius: 4px; font-size: 13px; color: var(--accent-secondary);">${k.key}</code></td>
                            <td style="font-weight: 600;">${k.requests}</td>
                            <td>${k.limit}</td>
                            <td><span class="badge badge-success">Active</span></td>
                            <td style="text-align: right;">
                                <button class="action-icon-btn" onclick="revokeKey(${k.id})" style="color: var(--danger-color); padding: 5px 10px; font-size: 12px; display: inline-flex;">Delete</button>
                            </td>
                        </tr>
                    `;
                }).join('');
                lucide.createIcons();

            } catch (err) {
                console.error(err);
                tableBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--danger-color);">Error fetching SQLite keys</td></tr>`;
            }
        }

        async function triggerKeyCreation() {
            try {
                const res = await fetch('/api/keys', { method: 'POST' });
                if (!res.ok) throw new Error('Key generation failed');

                const data = await res.json();
                
                document.getElementById('generated-key-box').innerText = data.key;
                document.getElementById('key-reveal-alert').classList.add('active');
                
                localStorage.setItem('d2m_last_key', data.key);
                document.getElementById('playground-api-key').value = data.key;
                
                document.getElementById('curl-snippet').innerText = `curl -X POST "http://127.0.0.1:8000/convert" \\\\
  -H "x-api-key: ${data.key}" \\\\
  -F "file=@sample.pdf"`;
                
                loadKeys();
            } catch (err) {
                alert(`Error: ${err.message}`);
            }
        }

        function copyGeneratedKey() {
            const keyText = document.getElementById('generated-key-box').innerText;
            navigator.clipboard.writeText(keyText);
            alert('API Key copied to clipboard! It is now loaded into the Playground header input.');
        }

        function dismissKeyAlert() {
            document.getElementById('key-reveal-alert').classList.remove('active');
        }

        async function revokeKey(keyId) {
            if (!confirm('Are you sure you want to delete this key? SQLite will erase its record.')) return;
            try {
                const res = await fetch(`/api/keys/${keyId}`, { method: 'DELETE' });
                if (!res.ok) throw new Error('Key deletion failed');
                loadKeys();
            } catch (err) {
                alert(`Error deleting key: ${err.message}`);
            }
        }
    </script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    return dashboard_html
