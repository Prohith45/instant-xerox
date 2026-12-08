"""Submit a PDF to the OS spooler without opening a print dialog."""

import os
from pathlib import Path
import platform
import re
import subprocess

from fastapi import HTTPException


def run_command(arguments):
    return subprocess.run(arguments, check=True, capture_output=True, text=True, timeout=60)


def execute_silent_print(file_path: Path, copies: int, page_range: str, duplex: bool) -> dict:
    file_path = Path(file_path).resolve()
    if not file_path.is_file():
        raise HTTPException(500, "Print PDF is missing; no print was submitted.")
    if os.getenv("PRINT_DRY_RUN") == "1":
        return {"dry_run": True, "output": "Print submission simulated."}
    page_range = page_range.strip()
    try:
        system = platform.system()
        if system == "Linux":
            target = os.getenv("PRINTER_NAME")
            if not target:
                try:
                    default = run_command(["lpstat", "-d"]).stdout.strip()
                except subprocess.CalledProcessError:
                    default = ""
                if not default or "no system default" in default.lower():
                    printers = run_command(["lpstat", "-p"]).stdout
                    names = re.findall(r"^printer\s+(\S+)", printers, re.MULTILINE)
                    target = next((name for name in names if name.upper() in ("PDF", "CUPS-PDF")), None)
                    if target is None:
                        raise HTTPException(500, "No default CUPS printer or PDF/CUPS-PDF printer configured. Set PRINTER_NAME.")
            command = ["lp", "-n", str(copies)]
            if target:
                command += ["-d", target]
            if page_range.lower() != "all":
                command += ["-P", page_range]
            command += ["-o", "sides=two-sided-long-edge" if duplex else "sides=one-sided", str(file_path)]
        elif system == "Windows":
            settings = [f"{copies}x"]
            if page_range.lower() != "all":
                settings.append(page_range)
            settings.append("duplex" if duplex else "simplex")
            command = [os.getenv("SUMATRA_PDF_PATH", "SumatraPDF.exe"), "-print-to-default",
                       "-print-settings", ",".join(settings), str(file_path)]
        else:
            raise HTTPException(500, f"Silent printing is unsupported on {system}.")
        result = run_command(command)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or str(error)).strip()
        raise HTTPException(500, f"Print spooler failed: {detail}") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HTTPException(500, f"Unable to run print spooler: {error}") from error
    return {"dry_run": False, "output": result.stdout.strip()}
