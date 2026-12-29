# Local Release Verification Checklist

- [ ] `python3 check.py` or project test suite passes offline.
- [ ] All enabled software library rules (`oidc-auth`, `postgres`, `otel-logging`) are respected.
- [ ] No secrets, credentials, or machine-local paths appear in tracked files.
