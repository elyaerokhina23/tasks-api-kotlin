#!/usr/bin/env bash
# Executes 3 independent Newman runs against fresh Kotlin JVMs, preserving failures and coverage.
# Prerequisites: mvn -B clean package; npm install --no-audit --no-fund; Python 3.
set -u -o pipefail
cd "$(dirname "$0")/.." || exit 1
rm -rf reports allure-results allure-report
mkdir -p reports allure-results
rm -f target/jacoco.exec
if [ -d .allure-history ]; then cp -R .allure-history allure-results/history; fi
failed=0
server_pid=''
stop_server() {
  if [ -n "$server_pid" ]; then
    if kill -0 "$server_pid" 2>/dev/null; then kill -TERM "$server_pid" 2>/dev/null || true; fi
    wait "$server_pid" 2>/dev/null || true
    server_pid=''
  fi
}
trap stop_server EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
for run in 1 2 3; do
  echo "=== Independent run $run/3 ==="
  # A new JVM (fresh state) for every repetition. JaCoCo appends coverage from all three.
  if curl --silent --max-time 1 --output /dev/null http://127.0.0.1:3000/tasks; then
    echo 'Port 3000 already serves HTTP. Stop the previous IDEA/server process.' | tee "reports/server-$run.log"
    echo 98 > "reports/exit-$run.txt"; failed=1; continue
  fi
  API_PORT=3000 java '-javaagent:target/agent/jacocoagent.jar=destfile=target/jacoco.exec,append=true,dumponexit=true' -jar target/tasks-api.jar > "reports/server-$run.log" 2>&1 &
  server_pid=$!
  ready=0
  for attempt in $(seq 1 40); do
    if ! kill -0 "$server_pid" 2>/dev/null; then break; fi
    if curl --fail --silent --max-time 1 http://127.0.0.1:3000/tasks >/dev/null; then ready=1; break; fi
    sleep 0.5
  done
  if [ "$ready" -eq 1 ]; then
    # No --bail, no --suppress-exit-code: DELETE still runs after assertion failures.
    ./node_modules/.bin/newman run tasks.postman_collection.json \
      -d data/cases.json -n 3 --timeout-request 5000 --timeout-script 5000 --timeout 120000 \
      -r cli,json,junit --reporter-json-export "reports/newman-$run.json" \
      --reporter-junit-export "reports/junit-$run.xml" 2>&1 | tee "reports/newman-$run.log"
    rc=${PIPESTATUS[0]}
  else
    echo 'Kotlin API failed readiness check.' | tee "reports/newman-$run.log"
    rc=99
  fi
  echo "$rc" > "reports/exit-$run.txt"
  if [ "$rc" -ne 0 ]; then failed=1; fi
  # SIGTERM lets JaCoCo dump data before Maven generates the report.
  stop_server
done
mvn -B org.jacoco:jacoco-maven-plugin:0.8.12:report > reports/jacoco.log 2>&1 || failed=1
if [ -d target/site/jacoco ]; then cp -R target/site/jacoco reports/coverage; fi
python3 scripts/report.py || failed=1
./node_modules/.bin/allure generate allure-results --clean -o allure-report || failed=1
if [ -d allure-report/history ]; then
  rm -rf .allure-history; cp -R allure-report/history .allure-history
fi
# A single HTML file is easier to view after downloading the artifact (optional second rendering).
if [ -f allure-report/index.html ]; then
  ./node_modules/.bin/allure generate allure-results --clean --single-file -o reports/allure-single || echo 'Single-file generation unavailable; use standard allure-report.'
else
  failed=1
fi
if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && [ -f reports/SUMMARY.md ]; then cat reports/SUMMARY.md >> "$GITHUB_STEP_SUMMARY"; fi
exit "$failed"
