# Proposal: put ~/prj-municipal-ledger under git with a private remote

Status: DRAFT. **Nothing here has been run.** Every step needs Charles's explicit OK,
and machine steps run one at a time (PoC plan, machine sequence step 2).
Branch name: `main`. Remote: **private** GitHub repo (the data and MGDPA work are not public).

## Finding from the repo snapshot (read on the box)
The existing `.env.example` appears to contain a real-looking value for `MGDPA_SMTP_PASSWORD`.
`.env.example` is meant to be committed, so **replace that value with an empty placeholder before the first commit**,
and Charles should consider rotating that mailbox password if it is real. The value is not repeated here.
Also, `data/` contains MGDPA drafts and `send_log.csv`; decide whether `data/` belongs in git.

## Before anything
- [ ] **Charles OK** Step 0 (read-only): list files that must never be committed.
  ```bash
  cd ~/prj-municipal-ledger
  ls -la
  cat .gitignore            # existing ignores .venv/ __pycache__/ *.pyc .env .dlt/secrets.toml .pytest_cache/ *.duckdb
  du -sh data .venv 2>/dev/null
  ```
  Do not print `.env` contents. Key names only: `cut -d= -f1 .env`.

## Steps (in order)
1. **Charles OK** - scrub the SMTP password value from `.env.example`, then apply `.gitignore.additions` (merge into existing `.gitignore`), so `.env`, `.venv`, `data/`, dumps are ignored.
2. **Charles OK** - initialize:
   ```bash
   git init -b main
   ```
3. **Charles OK** - stage and review BEFORE committing:
   ```bash
   git add -A
   git status
   git diff --cached --name-only
   git diff --cached --name-only | grep -Ei '(^|/)\.env($|\.)|secret|credential|\.pem$|\.key$|^data/|\.dump$|\.venv/' && echo "STOP: sensitive path staged"
   git check-ignore -v .env .venv data
   ```
   Expected: `.env` is NOT in the staged list, and `git check-ignore` prints a rule for `.env`.
   If `.env` is staged: `git rm --cached .env` and fix `.gitignore`.
4. **Charles OK** (optional but recommended) - secret scan of the staged content:
   ```bash
   gitleaks git --staged --redact .      # or: gitleaks protect --staged --redact
   ```
   Installing gitleaks is itself a machine change; skip if Charles prefers, the manual review in step 3 is the minimum.
5. **Charles OK** - first commit:
   ```bash
   git commit -m "Initial commit: Municipal Ledger repo"
   ```
6. **Charles OK** - create the PRIVATE remote and push (only if he wants a remote):
   ```bash
   gh repo create municipal-ledger --private --source=. --remote=origin --push
   # or, if the repo is created in the GitHub UI as Private:
   git remote add origin git@github.com:<owner>/municipal-ledger.git
   git push -u origin main
   ```
   Confirm afterwards on GitHub that the repo shows **Private**, and that `.env` is absent from the file list.
7. **Charles OK** (optional) - enable GitHub secret scanning / push protection on the private repo if available.

## Notes
- If `.env` was ever committed, removing it later does not remove it from history; that is why the review happens before the first commit.
- Owner of the remote (personal account vs an org) is Charles's choice.
- CI comes later; not part of this proposal.
