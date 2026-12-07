# OpenFlashAir

OpenFlashAir is a Windows desktop application for browsing and downloading photos from Toshiba FlashAir cards. It supports manual and automatic scans, thumbnails, ordered selections, and photo metadata. SKU mode keeps new photos in separate listing folders without writing confirmed duplicates into the next folder.

## Start

Use 64-bit Windows Python with Tcl/Tk, then run the commands in [BUILDING.md](BUILDING.md). See [USER-GUIDE.md](USER-GUIDE.md) for ordinary use and [SSC-TEST-AND-ROLLBACK.md](SSC-TEST-AND-ROLLBACK.md) for SKU use, safe upgrades and rollback.

- FlashAir W-04 has been tested. W-03 is expected to be compatible but not qualified; W-01/W-02 are unverified.
- Windows x64 is the build target; Linux/macOS application support is not claimed.
- This repository publishes source, not a new Windows installer. Older releases remain as historical records.
- Synchronized destinations are ordinary filesystem folders; the application neither signs into sync services nor verifies remote upload.

[Architecture](ARCHITECTURE.md) · [Changelog](CHANGELOG.md) · [Build and handoff](HANDOFF.md)

Application source is under the existing [MIT license](LICENSE). Vendored pystray and other resources retain their separate terms; see [Third-party notices](THIRD-PARTY-NOTICES.md) and [Artwork provenance](ARTWORK-PROVENANCE.md). OpenFlashAir is an independent project and is not affiliated with Toshiba or Kioxia.
