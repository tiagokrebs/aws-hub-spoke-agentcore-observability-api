# Hub-Spoke Cross-Account Observability Lambda (TypeScript)

TypeScript version of the Lambda function that queries Bedrock AgentCore metrics from a spoke account using cross-account role assumption.

## Architecture Overview

**Hub account** (your central account) → assumes role → **Spoke account** (where AgentCore runtime lives) → queries CloudWatch metrics

This is a TypeScript port of the Python Lambda in `lambda_python/` with identical functionality.

## Components

### 1. `src/index.ts`
The Lambda handler that:
- Assumes a role in the spoke account using STS
- Looks up AgentCore runtime ARN by name using pagination
- Queries CloudWatch metrics for invocations
- Returns time series data

**Key differences from Python:**
- Uses AWS SDK v3 with modular clients (`@aws-sdk/client-*`)
- Native async/await with TypeScript types
- Paginator pattern for `ListAgentRuntimes`

### 2. `create_lambda_roles.sh`
Same IAM role setup as Python version:
- **Hub**: Creates `HubAgentMetricsLambdaRole` with permission to assume spoke role
- **Spoke**: Creates `SpokeAgentMetricsRole` with permissions to read AgentCore and CloudWatch

### 3. `deploy_lambda.sh`
Deploys the TypeScript Lambda:
- Runs `npm install` and `npm run build` to compile TypeScript
- Packages `dist/` folder into zip
- Creates or updates Lambda function with Node.js 20 runtime
- Sets environment variables (without KMS encryption)

### 4. `invoke_lambda.sh`
Test script that:
- Invokes the Lambda function
- Parses and displays the response with formatted JSON

## Setup

### Prerequisites
- `.env` file with required variables (same as Python version):
  ```bash
  HUB_ACCOUNT_ID=<your-hub-account-id>
  SPOKE_ACCOUNT_ID=<spoke-account-id>
  HUB_PROFILE=<aws-cli-profile-for-hub>
  SPOKE_ROLE_NAME=<existing-role-with-admin-access-in-spoke>
  REGION=us-west-2
  ```

### Installation

1. Create IAM roles (same roles as Python version):
```bash
chmod +x create_lambda_roles.sh deploy_lambda.sh invoke_lambda.sh
./create_lambda_roles.sh
```

2. Deploy Lambda function:
```bash
./deploy_lambda.sh
```

3. Test:
```bash
./invoke_lambda.sh
```

## Development

### Build TypeScript locally:
```bash
npm install
npm run build
```

### Package for Lambda:
```bash
npm run package
```

### Clean build artifacts:
```bash
npm run clean
```

## TypeScript-Specific Notes

### AWS SDK v3
- Uses modular imports to reduce bundle size
- Each service is a separate package (`@aws-sdk/client-sts`, etc.)
- Credentials passed as config objects

### Pagination
Python uses `get_paginator()`, TypeScript uses `paginateListAgentRuntimes()` async iterator:
```typescript
for await (const page of paginator) {
  for (const runtime of page.agentRuntimes || []) {
    // process runtime
  }
}
```

### Type Safety
- Explicit types for credentials, return values
- Non-null assertions (`!`) where AWS SDK guarantees presence
- `aws-lambda` types for handler signature

## Expected Output

Same JSON structure as Python version:
```json
{
  "statusCode": 200,
  "body": {
    "invocations": [
      {
        "timestamp": "2026-01-07T12:48:00.000Z",
        "value": 1.0
      }
    ]
  }
}
```

## Troubleshooting

### Module not found errors
Run `npm install` to install dependencies

### Build errors
Check that TypeScript version is 5.x+ and Node.js is 20.x+

### KMS Access Denied
Deploy script automatically clears and recreates environment variables to remove KMS encryption (same fix as Python)

## Comparison with Python Version

| Feature | Python | TypeScript |
|---------|--------|------------|
| Runtime | Python 3.11 | Node.js 20 |
| SDK | boto3 | AWS SDK v3 |
| Package manager | None (single file) | npm |
| Build step | No | Yes (tsc) |
| Bundle size | Smaller | Larger (includes node_modules) |
| Type safety | Runtime only | Compile-time + runtime |
| Async pattern | async/await | async/await |
| Lambda name | `HubAgentMetricsLambda` | `HubAgentMetricsLambdaTS` |

Both versions share the same IAM roles and produce identical output.
