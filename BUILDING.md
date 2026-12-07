# Build and test on Windows x64

Use CPython 3.12.10 with Tcl/Tk, the pinned packages in `requirements-windows-build.txt`, and Inno Setup 6 (qualification uses 6.7.1). The pinned dependencies come from PyPI; a fresh machine needs normal access to PyPI and Python/Inno distributions, or an independently verified dependency cache. The source tree includes the required vendored pystray Python files and license texts, not a portable copy of the Windows toolchain.

From a clean checkout in PowerShell:

```powershell
py -3.12 -m venv .venv
$python = (Resolve-Path .venv/Scripts/python.exe).Path
& $python -m pip install -r requirements-windows-build.txt
$env:PYTHONPATH = (Resolve-Path vendor).Path
& $python -m unittest discover -s tests -v
Remove-Item Env:PYTHONPATH
$commit = (git rev-parse HEAD).Trim()
./packaging/build.ps1 -ReleaseLabel 0.2.0-ssc.2 -Python $python -PystraySource (Resolve-Path vendor/pystray).Path -BuildCommit $commit
& $python packaging/verify_packaged_resources.py dist/OpenFlashAir-0.2.0-ssc.2/OpenFlashAir
& <path-to-ISCC.exe> ./packaging/OpenFlashAir-0.2.0-ssc.2.iss
Get-FileHash -Algorithm SHA256 outputs/OpenFlashAir-Setup-0.2.0-ssc.2.exe
```

To run from source, keep `PYTHONPATH` pointing at `vendor` and run `& $python run_openflashair.py`. Do not share a virtual environment or reuse its binaries as release inputs.

The packaged build embeds the exact source commit and actual UTC build time. A fresh build is qualified by source, tests, assets and packaging, not by byte identity. The installer is unsigned; verify provenance before running it and do not assume a build is cleared for public redistribution. See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
