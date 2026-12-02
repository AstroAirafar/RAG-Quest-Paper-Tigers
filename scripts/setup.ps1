param([switch]$FetchDataset, [switch]$FetchModels)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE) { throw 'Python 3.12 virtual environment creation failed.' }
    $python = '.\.venv\Scripts\python.exe'
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
    & $python -c "import sqlite3, pdfplumber, docx, sqlglot, numpy, onnxruntime, tokenizers; sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE probe USING fts5(text)')"
    if ($LASTEXITCODE) { throw 'Required parsers, CPU model runtime or SQLite FTS5 unavailable.' }
    if ($FetchDataset) { & "$PSScriptRoot\fetch-dataset.ps1" }
    if ($FetchModels) {
        & $python -m scripts.fetch_models
        if ($LASTEXITCODE) { throw 'Pinned model download or checksum verification failed.' }
    }
} finally { Pop-Location }
