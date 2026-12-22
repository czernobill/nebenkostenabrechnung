"""PDF aus der fertigen Word-Datei: mit Microsoft Word, sonst mit LibreOffice."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WORD = """
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject Word.Application
try {
  $w.Visible = $false
  $w.DisplayAlerts = 0
  $d = $w.Documents.Open($env:NK_QUELLE, $false, $true, $false)
  $d.ExportAsFixedFormat($env:NK_ZIEL, 17)
  $d.Close($false)
} finally { $w.Quit($false) }
"""
OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _word_da() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"))
        return True
    except OSError:
        return False


def _libreoffice() -> str | None:
    orte = [Path(os.environ[v]) / "LibreOffice" / "program" / "soffice.com" for v in ("ProgramFiles", "ProgramFiles(x86)") if v in os.environ]
    return next((str(p) for p in orte if p.is_file()), None) or shutil.which("soffice")


def _mit_word(quelle: Path, ziel: Path) -> None:
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", WORD], check=True, capture_output=True, timeout=90,
                   creationflags=OHNE_FENSTER, env={**os.environ, "NK_QUELLE": str(quelle), "NK_ZIEL": str(ziel)})


def _mit_libreoffice(quelle: Path, ziel: Path) -> None:
    programm = _libreoffice()
    if not programm:
        raise FileNotFoundError("LibreOffice")
    # Eigenes Profil, damit es auch klappt, während LibreOffice geöffnet ist
    profil = (ziel.parent / "profil").resolve().as_uri()
    subprocess.run([programm, f"-env:UserInstallation={profil}", "--headless", "--convert-to", "pdf", "--outdir", str(ziel.parent), str(quelle)],
                   check=True, capture_output=True, timeout=120, creationflags=OHNE_FENSTER)


def schreibe(docx: Path) -> Path | None:
    """PDF neben der Word-Datei. None, wenn weder Word noch LibreOffice es erzeugen konnte."""
    docx = docx.resolve()
    ziel = docx.with_suffix(".pdf")
    ziel.unlink(missing_ok=True)  # nie eine veraltete PDF neben einer neuen Word-Datei
    for weg in ([_mit_word] if _word_da() else []) + [_mit_libreoffice]:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            neu = Path(tmp) / ziel.name
            try:
                weg(docx, neu)
                if neu.is_file() and neu.stat().st_size:
                    shutil.copyfile(neu, ziel)
                    return ziel
            except (OSError, subprocess.SubprocessError):
                continue
    return None
