#!/usr/bin/env bash
set -euo pipefail

REPO_NAME="accident"
DESCRIPTION="Accident situation report HWPX generator"
PRIVATE="true"

cd "$(dirname "$0")"

printf "GitHub username 또는 owner [119gpt333-sys]: "
read -r OWNER
OWNER=${OWNER:-119gpt333-sys}
export OWNER REPO_NAME DESCRIPTION PRIVATE

printf "GitHub PAT 입력(화면에 표시되지 않음): "
IFS= read -r -s GITHUB_TOKEN
printf "\n"

if [ -z "$GITHUB_TOKEN" ]; then
  echo "ERROR: GitHub PAT가 비어 있습니다." >&2
  exit 1
fi
export GITHUB_TOKEN

python3 - <<'PY'
import json, os, urllib.request, urllib.error, sys
owner=os.environ['OWNER']
repo=os.environ['REPO_NAME']
token=os.environ['GITHUB_TOKEN']
headers={
    'Authorization':'token '+token,
    'Accept':'application/vnd.github+json',
    'Content-Type':'application/json',
    'User-Agent':'accident-report-deploy-script',
}
# Verify token and show login only.
req=urllib.request.Request('https://api.github.com/user', headers=headers)
with urllib.request.urlopen(req, timeout=30) as r:
    user=json.loads(r.read().decode())
print('Authenticated as:', user.get('login'))

# Check repo.
req=urllib.request.Request(f'https://api.github.com/repos/{owner}/{repo}', headers=headers)
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        existing=json.loads(r.read().decode())
    print('Repository exists:', existing.get('html_url'))
except urllib.error.HTTPError as e:
    if e.code != 404:
        print(e.read().decode(errors='ignore'), file=sys.stderr)
        raise
    # Create under user or org depending owner.
    login=user.get('login')
    if owner == login:
        url='https://api.github.com/user/repos'
    else:
        url=f'https://api.github.com/orgs/{owner}/repos'
    body=json.dumps({
        'name': repo,
        'description': os.environ.get('DESCRIPTION',''),
        'private': os.environ.get('PRIVATE','true').lower() == 'true',
        'auto_init': False,
    }).encode()
    req=urllib.request.Request(url, data=body, method='POST', headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        created=json.loads(r.read().decode())
    print('Repository created:', created.get('html_url'))
PY

REMOTE="https://github.com/${OWNER}/${REPO_NAME}.git"
if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "$REMOTE"
else
  git remote add origin "$REMOTE"
fi

git branch -M main

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT
cat > "$tmpdir/askpass.sh" <<'SH'
#!/bin/sh
case "$1" in
  *Username*) printf '%s\n' "$OWNER" ;;
  *Password*) printf '%s\n' "$GITHUB_TOKEN" ;;
  *) printf '\n' ;;
esac
SH
chmod 700 "$tmpdir/askpass.sh"

GIT_ASKPASS="$tmpdir/askpass.sh" git push -u origin main

git remote set-url origin "$REMOTE"
echo "PUSH_DONE: $REMOTE"
echo "GitHub URL: https://github.com/${OWNER}/${REPO_NAME}"
