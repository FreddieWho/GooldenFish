#!/usr/bin/env bash
# Push GoldenSaltfish to GitHub.
# Run from Git Bash:  bash push_to_github.sh
# Requires git auth (PAT for HTTPS, or SSH key for the git@ URL below).
set -e

# SSH (user has configured SSH key)
REPO_URL="git@github.com:FreddieWho/GooldenFish.git"
# For HTTPS instead (needs a Personal Access Token, NOT your login password),
# comment the line above and uncomment below:
# REPO_URL="https://github.com/FreddieWho/GooldenFish.git"

MSG="Initial commit: GoldenSaltfish XACP project"

cd "/c/Users/Who's Studio/WorkBuddy/GoldenSaltfish"

# 1. init repo (if not already)
if [ ! -d .git ]; then
  git init -b main
fi

# 2. configure remote
if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "$REPO_URL"
else
  git remote add origin "$REPO_URL"
fi

# 3. commit .gitignore first
git add .gitignore
git commit -m "chore: add .gitignore" || echo "(.gitignore already committed)"

# 4. stage everything else and commit
git add -A
git commit -m "$MSG"

# 5. push
# If the remote repo already has content and push is rejected, run:
#   git pull --rebase origin main
# then re-run the push. Do NOT force-push a shared/public repo.
git push -u origin main

echo "DONE: pushed to $REPO_URL"
