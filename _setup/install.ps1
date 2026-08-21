$ErrorActionPreference = "Stop"

$Source = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$PrimaryTarget = "C:\TuranAI_ONE_FINAL"
$LegacyRoots = @("C:\TuranAI2", "C:\TuranAI")

function Get-CleanTarget {
    param([string]$Preferred)

    if (!(Test-Path $Preferred)) {
        return $Preferred
    }

    $Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $Candidate = "C:\TuranAI_ONE_FINAL_clean_$Stamp"
    if (!(Test-Path $Candidate)) {
        return $Candidate
    }

    return (Join-Path $env:USERPROFILE ("TuranAI_ONE_FINAL_clean_" + $Stamp))
}

function Test-WriteAccess {
    param([string]$Path)

    New-Item -ItemType Directory -Path $Path -Force | Out-Null
    $Probe = Join-Path $Path ".turan_write_test.tmp"
    "ok" | Set-Content -Path $Probe -Encoding ASCII
    Remove-Item $Probe -Force
}

Write-Host ""
Write-Host "=== TURAN AI ONE V23 WINDOWS INTELLIGENCE INSTALLER ===" -ForegroundColor Cyan
Write-Host "Source: $Source"

$Target = Get-CleanTarget $PrimaryTarget

try {
    Test-WriteAccess $Target
}
catch {
    $Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $Target = Join-Path $env:USERPROFILE ("TuranAI_ONE_FINAL_" + $Stamp)
    Write-Host "C:\ altina yazma izni yok. Kullanici klasorune geciliyor: $Target" -ForegroundColor Yellow
    Test-WriteAccess $Target
}

Write-Host "Temiz hedef: $Target" -ForegroundColor Green
Write-Host "Eski C:\TuranAI ve C:\TuranAI2 TASINMAYACAK / SILINMEYECEK." -ForegroundColor Yellow

# Locate Python 3.11+.
$Python = $null
try {
    $p = & py -3.11 -c "import sys;print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $p) { $Python = $p.Trim() }
} catch {}
if (-not $Python) {
    try {
        $p = & python -c "import sys;print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $p) { $Python = $p.Trim() }
    } catch {}
}
if (-not $Python) {
    throw "Python 3.11+ bulunamadi. Python kurulu olmadan Turan kurulamaz."
}

# Copy clean distribution only.
$Names = @(
    "turan","tests","deploy","assets","config","_setup","models","skills",
    "run.py","requirements-core.txt","requirements-optional.txt","pytest.ini",
    "README.txt","README_V23.txt","FINAL_VERIFICATION_V23.txt",
    "CODE_MANIFEST_SHA256_V23.txt","TURAN.bat"
)

foreach ($Name in $Names) {
    $Src = Join-Path $Source $Name
    if (Test-Path $Src) {
        Copy-Item $Src (Join-Path $Target $Name) -Recurse -Force
    }
}

foreach ($Dir in @("workspace","memory","logs","backups","candidates","models","skills","runtime")) {
    New-Item -ItemType Directory -Path (Join-Path $Target $Dir) -Force | Out-Null
}

# Archive only legacy DB files. Failure here must NOT kill installation.
$LegacyMemoryDest = Join-Path $Target "backups\legacy_memory"
New-Item -ItemType Directory -Path $LegacyMemoryDest -Force | Out-Null
foreach ($Legacy in $LegacyRoots) {
    $MemoryDir = Join-Path $Legacy "memory"
    if (Test-Path $MemoryDir) {
        try {
            Get-ChildItem $MemoryDir -Filter "*.db" -File -ErrorAction SilentlyContinue | ForEach-Object {
                $Prefix = (Split-Path $Legacy -Leaf)
                Copy-Item $_.FullName (Join-Path $LegacyMemoryDest ($Prefix + "_" + $_.Name)) -Force -ErrorAction SilentlyContinue
            }
        } catch {}
    }
}

# Reuse Turkish Vosk model if available. Failure here is optional.
$NewVosk = Join-Path $Target "models\vosk-model-small-tr-0.3"
if (!(Test-Path $NewVosk)) {
    foreach ($Legacy in $LegacyRoots) {
        $OldVosk = Join-Path $Legacy "models\vosk-model-small-tr-0.3"
        if (Test-Path $OldVosk) {
            try {
                Write-Host "Turkce Vosk modeli kopyalaniyor..." -ForegroundColor Cyan
                Copy-Item $OldVosk $NewVosk -Recurse -Force
                break
            } catch {
                Write-Host "Vosk modeli kopyalanamadi; core kuruluma devam ediliyor." -ForegroundColor Yellow
            }
        }
    }
}

# Create clean venv inside the NEW target.
$Venv = Join-Path $Target ".venv"
& $Python -m venv $Venv
if ($LASTEXITCODE -ne 0) { throw ".venv olusturulamadi." }

$Vpy = Join-Path $Venv "Scripts\python.exe"
if (!(Test-Path $Vpy)) { throw "Venv Python bulunamadi: $Vpy" }

& $Vpy -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip guncellenemedi." }

& $Vpy -m pip install -r (Join-Path $Target "requirements-core.txt")
if ($LASTEXITCODE -ne 0) { throw "Core Python paketleri kurulamadi." }

# V22.3: Windows UI Automation is a core Desktop Operator dependency.
& $Vpy -c "from pywinauto import Desktop; print('Windows UI Automation: PASS')"
if ($LASTEXITCODE -ne 0) { throw "Windows UI Automation (pywinauto) kurulamadi. V23 Windows Intelligence kabul testi calisamaz." }

# Install Chromium for the real browser validators. Edge fallback still exists.
try {
    Write-Host "Playwright Chromium hazirlaniyor..." -ForegroundColor Cyan
    & $Vpy -m playwright install chromium
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Chromium indirilemedi. Edge varsa validator onu kullanacak." -ForegroundColor Yellow
    }
} catch {
    Write-Host "Playwright browser kurulumu atlandi: $_" -ForegroundColor Yellow
}

# Run core regression BEFORE optional hardware packages.
Write-Host ""
Write-Host "Core regression test calisiyor..." -ForegroundColor Cyan
$env:TURAN_HOME = $Target
Push-Location $Target
& $Vpy -m turan.diagnostics
$CoreCode = $LASTEXITCODE
Pop-Location
if ($CoreCode -ne 0) {
    throw "Core regression testi FAIL. Yeni hedef korunuyor; eski Turan klasorlerine dokunulmadi."
}

# Optional hardware features. A failure is warning, not core failure.
Write-Host ""
Write-Host "Opsiyonel kamera/ses/game paketleri kuruluyor..." -ForegroundColor Cyan
& $Vpy -m pip install -r (Join-Path $Target "requirements-optional.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host "Bazi opsiyonel paketler kurulamadı. Core PASS; Full Hardware Test eksigi gosterecek." -ForegroundColor Yellow
}

# Desktop shortcut points at the ACTUAL clean target selected above.
try {
    $Desktop = [Environment]::GetFolderPath("Desktop")
    $Shell = New-Object -ComObject WScript.Shell
    $Shortcut = $Shell.CreateShortcut((Join-Path $Desktop "Turan AI ONE FINAL.lnk"))
    $Shortcut.TargetPath = (Join-Path $Target "TURAN.bat")
    $Shortcut.WorkingDirectory = $Target
    $Shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,25"
    $Shortcut.Save()
} catch {
    Write-Host "Masaustu kisayolu olusturulamadi: $_" -ForegroundColor Yellow
}

# Store actual install path for the user.
$LastPathFile = Join-Path $Source "LAST_INSTALL_PATH.txt"
# UTF-8 without BOM: TURAN.bat reads this first line via SET /P. A BOM can
# become part of the drive letter on Windows PowerShell 5.1 and break the
# automatic handoff to the freshly installed folder.
[System.IO.File]::WriteAllText($LastPathFile, $Target, (New-Object System.Text.UTF8Encoding($false)))

Write-Host ""
Write-Host "=========================================================" -ForegroundColor Green
Write-Host " TURAN AI ONE V23 WINDOWS INTELLIGENCE KURULDU - CORE TEST PASS" -ForegroundColor Green
Write-Host "=========================================================" -ForegroundColor Green
Write-Host "Kurulum klasoru: $Target" -ForegroundColor Green
Write-Host "Masaustu kisayolu: Turan AI ONE FINAL"
Write-Host ""
Write-Host "ONEMLI: Eski C:\TuranAI / C:\TuranAI2 / masaustu patchlerini HENUZ SILME."
Write-Host "Once menu [2] Core Test ve [3] Full Hardware Test sonucunu kontrol et."
