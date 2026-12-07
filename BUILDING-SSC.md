# OpenFlashAir 0.2.0-ssc.2 owner candidate

## Baseline and build
- Original Git tag v0.1.1: 22f6ec6655b23dc211189e8e533e75598f5d765b.
- Complete published OpenFlashAir-0.1.1-source-CLEAN.zip SHA-256: 0a1279cee11fb278d4c40dadb2ded21baa3bf7640ecebc41abda9587c5bec94c. The tag lacked openflashair/config_editor.py; the released source ZIP supplies it (SHA-256 564d75051d365941b7e503560bfaab851241cf27172fc8ebf0d2579b51053a97). Shared app Python modules were byte-identical.
- The SSC installer reads notices and licenses from the repository root; it no longer assumes an unpublished staging layout. It does not auto-launch.
- Windows x64 baseline: Python 3.12.10 with Tk, PyInstaller 6.22.3, Pillow 13.0.0, PyInstaller hooks 2026.8, six 1.17.0, pywin32-ctypes 0.2.3, pefile 2024.8.26, altgraph 0.17.5, setuptools 84.0.0, Inno Setup 6.7.1; vendored pystray 0.19.5 is included as source. This is a functional candidate, not a bit-for-bit recreation of the old installer, and the listed release versions are not a claim that every transitive dependency is hash-locked.

Run tests with `python -m unittest discover -s tests` on Windows with Tk. Run `./packaging/build.ps1 -ReleaseLabel 0.2.0-ssc.2 -Python <Python path> -PystraySource (Resolve-Path vendor/pystray).Path -BuildCommit <exact Git commit>`, then `python packaging/verify_packaged_resources.py dist/OpenFlashAir-0.2.0-ssc.2/OpenFlashAir`. Compile `packaging/OpenFlashAir-0.2.0-ssc.2.iss` with ISCC. The build records UTC time and the actual commit before compiling. See the hosted workflow for exact commands and outputs.

## SSC staging housekeeping (ssc.2)
Based on the qualified ssc.1 commit 1be274a5c507b1d7af28388031c243728b232149. This update applies the Windows Hidden attribute best-effort to the ordinary reserved child `.openflashair-staging`. It never changes a link or junction, arbitrary directories, or files in the staging folder. A single idle `rmdir` can remove only an empty staging directory. Existing SQLite history, selections, recovery fragments, journals, or surviving transfer leases prevent removal. During active writes a temporary lease and in-process guard protect staging. If a synchronized folder disallows the attribute or cleanup, transfer behavior is unchanged. File Explorer can still show hidden files if that viewing preference is enabled.
