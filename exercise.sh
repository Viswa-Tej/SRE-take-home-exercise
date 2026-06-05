#!/usr/bin/env bash
# quick smoke test — run this after docker-compose up
set -euo pipefail

BASE="${1:-http://localhost:8000}"

echo "=== health ==="
curl -sf "$BASE/healthz" | python -m json.tool

echo ""
echo "=== submit url job ==="
RESP=$(curl -sf -X POST "$BASE/jobs/url" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com", "client_id": "smoke-001"}')
echo "$RESP" | python -m json.tool
JOB_ID=$(echo "$RESP" | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

echo ""
echo "=== same client_id again (should return same job) ==="
RESP2=$(curl -sf -X POST "$BASE/jobs/url" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com", "client_id": "smoke-001"}')
ID2=$(echo "$RESP2" | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
if [ "$JOB_ID" = "$ID2" ]; then
  echo "idempotency works (same id: $JOB_ID)"
else
  echo "FAIL: got different id $ID2"
fi

echo ""
echo "=== poll until done ==="
for i in $(seq 1 30); do
  STATUS=$(curl -sf "$BASE/jobs/$JOB_ID" | python -c "import sys,json; print(json.load(sys.stdin)['status'])")
  echo "  $i: $STATUS"
  [[ "$STATUS" == "succeeded" || "$STATUS" == "failed" ]] && break
  sleep 1
done

echo ""
echo "=== result ==="
curl -sf "$BASE/jobs/$JOB_ID/result" | python -m json.tool

echo ""
echo "=== submit text job ==="
TRESP=$(curl -sf -X POST "$BASE/jobs/text" \
  -H "Content-Type: application/json" \
  -d '{"text": "the quick brown fox jumps over the lazy dog the fox"}')
TID=$(echo "$TRESP" | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
sleep 2
curl -sf "$BASE/jobs/$TID/result" | python -m json.tool

echo ""
echo "=== bad url (expect 422) ==="
curl -s -o /dev/null -w "status: %{http_code}\n" \
  -X POST "$BASE/jobs/url" -H "Content-Type: application/json" -d '{"url": "not-a-url"}'

echo ""
echo "=== recent jobs ==="
curl -sf "$BASE/jobs?limit=5" | python -m json.tool

echo ""
echo "done. see $BASE/docs for the full api."
