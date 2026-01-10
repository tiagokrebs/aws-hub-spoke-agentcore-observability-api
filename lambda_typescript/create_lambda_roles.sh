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
: "${SPOKE_ACCOUNT_ID:?must be set}"
: "${HUB_PROFILE:?must be set}"
: "${SPOKE_ROLE_NAME:?must be set}"   # SpokeExecutionRole
: "${REGION:?must be set}"

HUB_LAMBDA_ROLE_NAME="HubAgentMetricsLambdaRole"
SPOKE_METRICS_ROLE_NAME="SpokeAgentMetricsRole"

echo "Hub account:   ${HUB_ACCOUNT_ID} (profile ${HUB_PROFILE})"
echo "Spoke account: ${SPOKE_ACCOUNT_ID} (role ${SPOKE_ROLE_NAME})"
echo "Region:        ${REGION}"
echo

# === 1. Assume SpokeExecutionRole into a temporary "spoke-from-hub" profile ===

SPOKE_ROLE_ARN="arn:aws:iam::${SPOKE_ACCOUNT_ID}:role/${SPOKE_ROLE_NAME}"
TMP_PROFILE="spoke-from-hub"

echo "Assuming spoke role ${SPOKE_ROLE_ARN} using hub profile ${HUB_PROFILE} ..."
read -r AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN < <(
  aws sts assume-role \
    --role-arn "${SPOKE_ROLE_ARN}" \
    --role-session-name "hub-to-spoke-setup" \
    --profile "${HUB_PROFILE}" \
    --region "${REGION}" \
    --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
    --output text
)

aws configure set aws_access_key_id     "${AWS_ACCESS_KEY_ID}"     --profile "${TMP_PROFILE}"
aws configure set aws_secret_access_key "${AWS_SECRET_ACCESS_KEY}" --profile "${TMP_PROFILE}"
aws configure set aws_session_token     "${AWS_SESSION_TOKEN}"     --profile "${TMP_PROFILE}"

echo "Created temporary profile ${TMP_PROFILE} for spoke operations"
echo

# === 2. Create or update HubAgentMetricsLambdaRole in hub ===

echo "[Hub] Creating trust policy for ${HUB_LAMBDA_ROLE_NAME} ..."
cat > hub-lambda-trust.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Service": "lambda.amazonaws.com"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
EOF

set +e
aws iam get-role \
  --role-name "${HUB_LAMBDA_ROLE_NAME}" \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" >/dev/null 2>&1
hub_role_exists=$?
set -e

if [[ $hub_role_exists -ne 0 ]]; then
  echo "[Hub] Creating role ${HUB_LAMBDA_ROLE_NAME} ..."
  aws iam create-role \
    --role-name "${HUB_LAMBDA_ROLE_NAME}" \
    --assume-role-policy-document file://hub-lambda-trust.json \
    --profile "${HUB_PROFILE}" \
    --region "${REGION}" >/dev/null
else
  echo "[Hub] Role ${HUB_LAMBDA_ROLE_NAME} exists; updating trust policy ..."
  aws iam update-assume-role-policy \
    --role-name "${HUB_LAMBDA_ROLE_NAME}" \
    --policy-document file://hub-lambda-trust.json \
    --profile "${HUB_PROFILE}" \
    --region "${REGION}" >/dev/null
fi

echo "[Hub] Attaching AWSLambdaBasicExecutionRole to ${HUB_LAMBDA_ROLE_NAME} ..."
aws iam attach-role-policy \
  --role-name "${HUB_LAMBDA_ROLE_NAME}" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" >/dev/null 2>&1 || true

echo "[Hub] Creating inline policy so hub role can assume spoke metrics role ..."
cat > hub-assume-spoke.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AssumeSpokeMetricsRole",
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Resource": "arn:aws:iam::${SPOKE_ACCOUNT_ID}:role/${SPOKE_METRICS_ROLE_NAME}"
    }
  ]
}
EOF

aws iam put-role-policy \
  --role-name "${HUB_LAMBDA_ROLE_NAME}" \
  --policy-name "AssumeSpokeAgentMetricsRole" \
  --policy-document file://hub-assume-spoke.json \
  --profile "${HUB_PROFILE}" \
  --region "${REGION}" >/dev/null

# Wait for IAM eventual consistency so the role ARN is usable as a principal
echo "[Hub] Waiting for ${HUB_LAMBDA_ROLE_NAME} to be visible in IAM ..."
HUB_ROLE_ARN=""
for i in {1..10}; do
  HUB_ROLE_ARN=$(aws iam get-role \
    --role-name "${HUB_LAMBDA_ROLE_NAME}" \
    --profile "${HUB_PROFILE}" \
    --region "${REGION}" \
    --query 'Role.Arn' \
    --output text 2>/dev/null || true)
  if [[ -n "${HUB_ROLE_ARN}" && "${HUB_ROLE_ARN}" != "None" ]]; then
    echo "[Hub] Role visible (attempt $i): ${HUB_ROLE_ARN}"
    break
  fi
  echo "[Hub] Role not visible yet, sleeping 3s (attempt $i/10)..."
  sleep 3
done

if [[ -z "${HUB_ROLE_ARN}" || "${HUB_ROLE_ARN}" == "None" ]]; then
  echo "ERROR: Hub role ARN still not visible after retries" >&2
  exit 1
fi
echo

# === 3. Create or update SpokeAgentMetricsRole in spoke and trust the hub role ARN ===

set +e
aws iam get-role \
  --role-name "${SPOKE_METRICS_ROLE_NAME}" \
  --profile "${TMP_PROFILE}" \
  --region "${REGION}" >/dev/null 2>&1
spoke_role_exists=$?
set -e

if [[ $spoke_role_exists -ne 0 ]]; then
  echo "[Spoke] Creating placeholder role ${SPOKE_METRICS_ROLE_NAME} with minimal trust ..."
  aws iam create-role \
    --role-name "${SPOKE_METRICS_ROLE_NAME}" \
    --assume-role-policy-document '{
      "Version": "2012-10-17",
      "Statement": [
        {
          "Effect": "Deny",
          "Principal": { "AWS": "*" },
          "Action": "sts:AssumeRole"
        }
      ]
    }' \
    --profile "${TMP_PROFILE}" \
    --region "${REGION}" >/dev/null
else
  echo "[Spoke] Role ${SPOKE_METRICS_ROLE_NAME} exists ..."
fi

echo "[Spoke] Updating trust policy for ${SPOKE_METRICS_ROLE_NAME} to trust hub Lambda role ARN ..."
cat > spoke-trust.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "AWS": "${HUB_ROLE_ARN}"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
EOF

aws iam update-assume-role-policy \
  --role-name "${SPOKE_METRICS_ROLE_NAME}" \
  --policy-document file://spoke-trust.json \
  --profile "${TMP_PROFILE}" \
  --region "${REGION}" >/dev/null

echo "[Spoke] Attaching metrics permissions to ${SPOKE_METRICS_ROLE_NAME} ..."
cat > spoke-metrics-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AgentCoreListRuntimes",
      "Effect": "Allow",
      "Action": [
        "bedrock-agentcore:ListAgentRuntimes"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudWatchGetMetrics",
      "Effect": "Allow",
      "Action": [
        "cloudwatch:GetMetricData",
        "cloudwatch:ListMetrics"
      ],
      "Resource": "*"
    }
  ]
}
EOF

aws iam put-role-policy \
  --role-name "${SPOKE_METRICS_ROLE_NAME}" \
  --policy-name "SpokeAgentMetricsPolicy" \
  --policy-document file://spoke-metrics-policy.json \
  --profile "${TMP_PROFILE}" \
  --region "${REGION}" >/dev/null

echo
echo "Done."
echo "Hub Lambda role   : ${HUB_ROLE_ARN}"
echo "Spoke metrics role: arn:aws:iam::${SPOKE_ACCOUNT_ID}:role/${SPOKE_METRICS_ROLE_NAME}"
echo
echo "Use HubAgentMetricsLambdaRole as the Lambda execution role in the hub;"
echo "set SPOKE_ACCOUNT_ID and SPOKE_ROLE_NAME=${SPOKE_METRICS_ROLE_NAME} in the Lambda env."
