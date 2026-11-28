#!/bin/bash
cd "$(dirname "$0")"
if ! command -v git >/dev/null 2>&1; then
  echo "Git is not installed. Follow docs/GITHUB_PUBLISH_GUIDE.md to upload via your browser (no code required)."
  exit 1
fi
read -p "Paste your empty GitHub repo URL (e.g. https://github.com/yourname/Lairiat.git): " REPO_URL
git init
git add .
git commit -m "Initial release: Lairiat v1.0"
git branch -M main
git remote add origin "$REPO_URL"
git push -u origin main
echo ""
echo "Done! Your Lairiat repository is live on GitHub."
