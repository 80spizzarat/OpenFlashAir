# Development handoff

The authoritative source is the reviewed default branch of this repository. The accepted Windows candidate 0.2.0-ssc.2 was built at commit `2e9ab1f9e7a06c771e6c31b13fefe204ed0ff7ee`. Later consolidation updates build and documentation only; it does not relabel that original installer or change its embedded commit. The prior candidate 0.2.0-ssc.1 was built at `1be274a5c507b1d7af28388031c243728b232149`. The historical public v0.1.1 ref was incomplete: its separately released source archive supplied `openflashair/config_editor.py`. The current tree includes that module, tests, runtime assets, vendored source/notices and the installer scripts.

Follow [BUILDING.md](BUILDING.md) and [SSC-TEST-AND-ROLLBACK.md](SSC-TEST-AND-ROLLBACK.md). The Windows verification workflow uses the exact source checkout: it does not read a prior installer, download a prior source archive, use a local computer, or upload any binary. Owner installation and physical camera/sync acceptance are separate checks.

Do not add settings, private artifacts, photos, credentials, or personal test data to Git. Synthetic test fixtures and the notices required by tracked third-party source belong here. See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) before considering distribution of a built installer.
