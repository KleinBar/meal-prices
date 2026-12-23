#!/bin/bash
# Daily prices from Google Cloud Run in Tel Aviv, where all six chains answer. Runs inside a fresh clone that can push.
# A chain that fails keeps its last prices. Job and schedule: project kleinbar-prices, region me-west1.
set -u
git config user.name "prices-bot"
git config user.email "prices-bot@users.noreply.github.com"
python -m unittest discover -s tests || exit 1
failed=0
for attempt in 1 2 3; do
  failed=0
  timeout 90 python pipeline/site_extra.py >/dev/null 2>&1 || echo "site_extra failed, keeping previous"
  for c in shufersal carrefour victory yohananof osherad ramilevi; do
    timeout 420 python pipeline/publish_prices.py --chains $c --out docs/prices.json > /tmp/log 2>&1 || failed=1
    grep -q "NOT UPDATED" /tmp/log && failed=1
    echo "$c: $(tr '\n' ' ' < /tmp/log | cut -c1-600)"
  done
  git add docs/prices.json data/site_extra.json
  if git diff --cached --quiet; then echo "RESULT no change, failed=$failed"; exit $failed; fi
  git commit -q -m "Prices $(TZ=Asia/Jerusalem date +%F) (from Google Cloud)"
  if git push -q origin HEAD:main; then echo "RESULT pushed, failed=$failed"; exit $failed; fi
  echo "push failed (attempt $attempt): someone else published, starting from the new file"
  git fetch -q origin && git reset -q --hard origin/main
done
echo "RESULT not pushed"; exit 1
