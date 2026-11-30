
$ErrorActionPreference = "Stop"

$root = Get-Location

# Pemetaan nama file berdasarkan nama rumah sakit
$renameMap = @{
    "Eka Hospital" = @{
        "TARIF 2026 - Eka HOSPITAL PLUIT atau RSKIA Eka Family.cleaned 1.pdf" = "2026_Eka Hospital Pluit.pdf"
    }

    "Mayapada Hospital" = @{
        "TARIF 2026 - RS Mayapada Hospital Bandung 08062026 1.pdf" = "2026_Mayapada Hospital Bandung.pdf"
        "TARIF 2026 - RS Mayapada Hospital Surabaya 1.pdf" = "2026_Mayapada Hospital Surabaya.pdf"
    }

    "Premier" = @{
        "Buku_Tarif_RS Premier Jatinegara_2026_REV_V6_Uncontrolled Copy.cleaned.pdf" = "2026_RS Premier Jatinegara.pdf"
    }

    "Primaya Hospital" = @{
        "9 Buku Tarif - Primaya Hospital Semarang.pdf" = "2026_Primaya Hospital Semarang.pdf"
    }

    "Siloam Hospitals" = @{
        "Buku Tarif Siloam Hospitals Surabaya 2026 1.pdf" = "2026_Siloam Hospitals Surabaya.pdf"
        "Siloam Hospital Mampang - Buku Tariff 2026_NEW.pdf" = "2026_Siloam Hospitals Mampang.pdf"
        "TARIF 2026  - Siloam Hospitals Banjarmasin (updated).pdf" = "2026_Siloam Hospitals Banjarmasin.pdf"
        "Tarif 2026 - Siloam Hospitals Bangka Belitung.pdf" = "2026_Siloam Hospitals Bangka Belitung.pdf"
        "TARIF 2026 - Siloam Sriwijaya Palembang 1.pdf" = "2026_Siloam Sriwijaya Palembang.pdf"
    }
}

foreach ($folder in $renameMap.Keys) {

    $folderPath = Join-Path $root $folder

    if (!(Test-Path $folderPath)) {
        Write-Host "Folder tidak ditemukan: $folder" -ForegroundColor Yellow
        continue
    }

    foreach ($oldName in $renameMap[$folder].Keys) {

        $newName = $renameMap[$folder][$oldName]

        $oldPath = Join-Path $folderPath $oldName
        $newPath = Join-Path $folderPath $newName

        if (Test-Path $oldPath) {

            if (Test-Path $newPath) {
                Write-Host "SKIP: Nama tujuan sudah ada: $newName" -ForegroundColor Yellow
                continue
            }

            Rename-Item -LiteralPath $oldPath -NewName $newName

            Write-Host "RENAMED: $oldName -> $newName" -ForegroundColor Green
        }
        else {
            Write-Host "NOT FOUND: $oldName" -ForegroundColor Red
        }
    }
}

Write-Host "`nProses rename selesai!" -ForegroundColor Cyan
