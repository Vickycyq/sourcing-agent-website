#!/usr/bin/env bash
# Submit every URL in sitemap.xml to IndexNow (Bing, Yandex, Seznam, Naver, Yep).
#
# Usage:
#   ./scripts/indexnow.sh              # submit all URLs from sitemap.xml
#   ./scripts/indexnow.sh <url> [...]  # submit specific URLs only
#
# The key below must match the file <key>.txt published at the site root
# (https://fulfill-lab.cn/6b65f95f56ac59f5430f409ba163f8b5.txt).

set -euo pipefail

HOST="fulfill-lab.cn"
KEY="6b65f95f56ac59f5430f409ba163f8b5"
KEY_LOCATION="https://${HOST}/${KEY}.txt"
ENDPOINT="https://api.indexnow.org/indexnow"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ "$#" -gt 0 ]; then
  URLS=("$@")
else
  URLS=($(grep -o '<loc>[^<]*</loc>' "${ROOT}/sitemap.xml" | sed -e 's|<loc>||' -e 's|</loc>||'))
fi

if [ "${#URLS[@]}" -eq 0 ]; then
  echo "No URLs found. Check sitemap.xml." >&2
  exit 1
fi

echo "Submitting ${#URLS[@]} URL(s) to IndexNow..."

# Build the JSON payload without needing jq.
{
  printf '{"host":"%s","key":"%s","keyLocation":"%s","urlList":[' "${HOST}" "${KEY}" "${KEY_LOCATION}"
  first=1
  for u in "${URLS[@]}"; do
    if [ $first -eq 1 ]; then first=0; else printf ','; fi
    printf '"%s"' "$u"
  done
  printf ']}'
} > /tmp/indexnow-payload.json

HTTP_CODE=$(curl -s -o /tmp/indexnow-response.txt -w '%{http_code}' \
  -X POST "${ENDPOINT}" \
  -H 'Content-Type: application/json; charset=utf-8' \
  --data-binary @/tmp/indexnow-payload.json)

echo "HTTP ${HTTP_CODE}"
case "${HTTP_CODE}" in
  200) echo "OK — URLs accepted." ;;
  202) echo "Accepted — key validation pending." ;;
  400) echo "Bad request — check the JSON payload." ;;
  403) echo "Forbidden — key file not reachable at ${KEY_LOCATION}." ;;
  422) echo "Unprocessable — URLs do not belong to ${HOST} or key mismatch." ;;
  429) echo "Too many requests — retry later." ;;
  *)   echo "Unexpected response:"; cat /tmp/indexnow-response.txt ;;
esac
