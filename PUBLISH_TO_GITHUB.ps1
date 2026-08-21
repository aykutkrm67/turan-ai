$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "TURAN AI - GitHub Publisher" -ForegroundColor Cyan
Write-Host "==========================="

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git bulunamadi. Once Git for Windows kurun."
}

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Host "GitHub CLI bulunamadi." -ForegroundColor Yellow
    $answer = Read-Host "winget ile GitHub CLI kurulsun mu? (E/H)"
    if ($answer -notmatch '^[EeYy]') { throw "GitHub CLI gerekli." }
    winget install --id GitHub.cli -e --source winget
    $env:Path += ";$env:ProgramFiles\GitHub CLI"
}

try { gh auth status 2>$null | Out-Null } catch { }
if ($LASTEXITCODE -ne 0) {
    Write-Host "GitHub girisi tarayicida aciliyor..." -ForegroundColor Yellow
    gh auth login -h github.com -p https -w
}

$repo = "aykutkrm67/turan-ai"
$visibility = Read-Host "Repo public olsun mu? (E/H, H=private)"
$visibilityFlag = if ($visibility -match '^[EeYy]') { "--public" } else { "--private" }

if (-not (Test-Path ".git")) {
    git init -b main
    git config user.name "Aykut Kırım"
    git config user.email "aykutkrm67@users.noreply.github.com"
    git add -- README.md SECURITY.md CONTRIBUTING.md CHANGELOG.md LICENSE THIRD_PARTY_NOTICES.md `
        requirements-core.txt requirements-optional.txt requirements-dev.txt pytest.ini run.py TURAN.bat `
        CODE_MANIFEST_SHA256_V23.txt FINAL_VERIFICATION_V23.txt README.txt README_V23.txt PUBLISH_TO_GITHUB.ps1 `
        .gitignore .github docs _setup assets config deploy models skills tests turan
    git commit -m "Publish Turan AI V23"
}

$existing = gh repo view $repo --json nameWithOwner 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "Repo zaten var: $repo" -ForegroundColor Green
    if (-not (git remote | Select-String '^origin$')) {
        git remote add origin "https://github.com/$repo.git"
    }
    git push -u origin main
} else {
    gh repo create $repo $visibilityFlag --description "Turan AI V23 - Windows Intelligence, Multi-Brain local AI agent and verified computer operator" --source . --remote origin --push
}

Write-Host ""
Write-Host "Yayinlandi: https://github.com/$repo" -ForegroundColor Green
