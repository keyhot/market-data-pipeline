"""Stream operations (#43): the watchdog, the OBS scene spec and the soak report.

Promoted out of scripts/ so the logic is importable. The stream group (restructure
P3): `director/`, `broadcast/`, `music/` and `obs/` (control, scene, events) live
here; the old paths that systemd and the docs invoke are thin shims.
Importing the package runs nothing.
"""
