# Municipal Ledger backlog

- [ ] **Rotate the SMTP password (security, high).** The real MGDPA_SMTP_PASSWORD was in `.env.example`. Rotate it in Namecheap PrivateEmail and put the new value only in `.env`. Replace `.env.example` with the sanitized key-names-only version (`platform/`). Confirm the old value never got into git, then delete the box snapshot's copy. (Added Dec 13, 2026)
