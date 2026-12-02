param([switch]$FetchDataset)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE) { throw 'Python 3.12 virtual environment creation failed.' }
    $python = '.\.venv\Scripts\python.exe'
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
    & $python -c "import sqlite3; import pdfplumber, docx; sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE probe USING fts5(text)')"
    if ($LASTEXITCODE) { throw 'The PDF/DOCX readers and SQLite FTS5 are required.' }
    if ($FetchDataset) { & "$PSScriptRoot\fetch-dataset.ps1" }
} finally { Pop-Location }
