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

: "${HUB_ACCOUNT_ID:?must be set}"
: "${HUB_PROFILE:?must be set}"
: "${REGION:?must be set}"

LAMBDA_NAME="HubAgentMetricsLambdaTS"
HUB_LAMBDA_ROLE_NAME="HubAgentMetricsLambdaRole"
ZIP_FILE="function.zip"

echo "Building TypeScript Lambda ${LAMBDA_NAME} in hub account ${HUB_ACCOUNT_ID} (${REGION}) using profile ${HUB_PROFILE}"
echo

if [[ ! -f package.json ]]; then
  echo "ERROR: package.json not found in $(pwd)" >&2
  exit 1
fi

echo "Installing dependencies ..."
npm install

echo "Building TypeScript ..."
npm run build

echo "Packaging dist/ into ${ZIP_FILE} ..."
rm -f "${ZIP_FILE}"
cd dist
zip -r ../"${ZIP_FILE}" . >/dev/null
cd ..

LAMBDA_ROLE_ARN="arn:aws:iam::${HUB_ACCOUNT_ID}:role/${HUB_LAMBDA_ROLE_NAME}"
echo "Using execution role ARN: ${LAMBDA_ROLE_ARN}"
echo

# Try to create the function; if it exists, update code instead
set +e
aws lambda get-function \
  --function-name "${LAMBDA_NAME}" \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" \
  --no-cli-pager >/dev/null 2>&1
exists=$?
set -e

if [[ $exists -ne 0 ]]; then
  echo "Lambda ${LAMBDA_NAME} does not exist; creating ..."
  aws lambda create-function \
    --function-name "${LAMBDA_NAME}" \
    --runtime nodejs20.x \
    --role "${LAMBDA_ROLE_ARN}" \
    --handler index.handler \
    --zip-file "fileb://${ZIP_FILE}" \
    --timeout 60 \
    --memory-size 256 \
    --profile "${HUB_PROFILE}" \
    --region "${REGION}" \
    --no-cli-pager
else
  echo "Lambda ${LAMBDA_NAME} exists; updating code ..."
  aws lambda update-function-code \
    --function-name "${LAMBDA_NAME}" \
    --zip-file "fileb://${ZIP_FILE}" \
    --profile "${HUB_PROFILE}" \
    --region "${REGION}" \
    --no-cli-pager

  echo "Waiting 5s for code update to complete ..."
  sleep 5
fi

echo
echo "Clearing KMS encryption by recreating environment variables ..."
# First clear the environment
aws lambda update-function-configuration \
  --function-name "${LAMBDA_NAME}" \
  --environment "Variables={}" \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" \
  --no-cli-pager >/dev/null

echo "Waiting 3s for environment clear ..."
sleep 3

echo "Setting environment variables without KMS encryption ..."
aws lambda update-function-configuration \
  --function-name "${LAMBDA_NAME}" \
  --environment "Variables={HUB_ACCOUNT_ID=${HUB_ACCOUNT_ID},SPOKE_ACCOUNT_ID=${SPOKE_ACCOUNT_ID},SPOKE_ROLE_NAME=SpokeAgentMetricsRole,REGION=${REGION},AGENT_RUNTIME_NAME=my_agent_with_gateway,ENDPOINT_NAME=DEFAULT}" \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" \
  --no-cli-pager

echo
echo "Deployment complete. Test invoke with:"
echo "  aws lambda invoke \\"
echo "    --function-name ${LAMBDA_NAME} \\"
echo "    --payload '{}' \\"
echo "    --cli-binary-format raw-in-base64-out \\"
echo "    --profile ${HUB_PROFILE} \\"
echo "    --region ${REGION} response.json"
