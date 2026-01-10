#!/usr/bin/env bash
set -euo pipefail

# Load .env
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
else
  echo ".env file not found in $(pwd)" >&2
  exit 1
fi

: "${HUB_PROFILE:?must be set}"
: "${REGION:?must be set}"

LAMBDA_NAME="HubAgentMetricsLambdaTS"
OUTPUT_FILE="response.json"
AGENT_RUNTIME_NAME="${AGENT_RUNTIME_NAME:-my_agent_with_gateway}"
ENDPOINT_NAME="${ENDPOINT_NAME:-DEFAULT}"

echo "Invoking Lambda ${LAMBDA_NAME} in region ${REGION} using profile ${HUB_PROFILE}"
echo "Agent Runtime: ${AGENT_RUNTIME_NAME}, Endpoint: ${ENDPOINT_NAME}"
echo

PAYLOAD=$(cat <<EOF
{
  "agentRuntimeName": "${AGENT_RUNTIME_NAME}",
  "endpointName": "${ENDPOINT_NAME}"
}
EOF
)

aws lambda invoke \
  --function-name "${LAMBDA_NAME}" \
  --payload "${PAYLOAD}" \
  --cli-binary-format raw-in-base64-out \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" \
  "${OUTPUT_FILE}" \
  --no-cli-pager

echo
echo "Response saved to ${OUTPUT_FILE}"
echo
echo "=== Lambda Response ==="
RESPONSE=$(cat "${OUTPUT_FILE}")
echo "${RESPONSE}" | python3 -c "
import sys, json
resp = json.load(sys.stdin)
print(json.dumps(resp, indent=2))
if 'body' in resp:
    body = json.loads(resp['body'])
    print('\n=== Parsed Body ===')
    print(json.dumps(body, indent=2))
"
echo
