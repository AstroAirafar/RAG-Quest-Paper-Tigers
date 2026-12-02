$ErrorActionPreference = 'Stop'
$revision = '3cfed5eebc228d1e5873160a139c9e3eee271046'
$destination = Join-Path (Split-Path $PSScriptRoot -Parent) 'data/raw/mwi_dataset'
if (Test-Path -LiteralPath $destination) {
    $head = git -C $destination rev-parse HEAD
    if ($LASTEXITCODE -or $head -ne $revision) { throw "Existing dataset differs from pin $revision. Supply a separate checkout." }
    $changes = git --no-optional-locks -C $destination status --porcelain --untracked-files=all
    if ($LASTEXITCODE -or $changes) { throw 'Existing dataset has local changes. Inspect it before use.' }
    Write-Output "Found dataset at $revision"
    return
}
git clone --no-checkout https://github.com/Application-Club-MNNIT/mwi_dataset.git $destination
if ($LASTEXITCODE) { throw 'Dataset clone failed.' }
git -C $destination checkout --detach $revision
if ($LASTEXITCODE) { throw 'Pinned dataset checkout failed.' }
Write-Output "Dataset ready at $revision"
