# Hub-Spoke Cross-Account Observability Lambda

Lambda function that queries Bedrock AgentCore metrics from a spoke account using cross-account role assumption.

## Architecture Overview

**Hub account** (your central account) → assumes role → **Spoke account** (where AgentCore runtime lives) → queries CloudWatch metrics

## Components

### 1. `lambda_function.py`
The Lambda function that:
- Assumes a role in the spoke account using STS
- Looks up AgentCore runtime ARN by name
- Queries CloudWatch metrics for invocations
- Returns time series data

### 2. `create_lambda_roles.sh`
Sets up IAM roles in both accounts:
- **Hub**: Creates `HubAgentMetricsLambdaRole` with permission to assume spoke role
- **Spoke**: Creates `SpokeAgentMetricsRole` with permissions to read AgentCore and CloudWatch

### 3. `deploy_lamda.sh`
Deploys/updates the Lambda function:
- Packages Python code into zip
- Creates or updates Lambda function
- Sets environment variables (without KMS encryption)

### 4. `invoke_lambda.sh`
Test script that:
- Invokes the Lambda function
- Parses and displays the response with formatted JSON

## How It Works

### Security Model

**Trust chain:**
1. You → Hub account (your AWS credentials)
2. Lambda service → HubAgentMetricsLambdaRole (Lambda service trust)
3. HubAgentMetricsLambdaRole → SpokeAgentMetricsRole (cross-account assume)
4. SpokeAgentMetricsRole → Bedrock AgentCore + CloudWatch (IAM permissions)

**Least privilege:**
- Hub Lambda only gets metrics reading permissions in spoke
- Can't modify resources, only read observability data
- Scoped to specific services (AgentCore, CloudWatch)

### Role Creation Details

#### Step 1: Access Spoke Account
- Uses your existing `SpokeExecutionRole` to get temporary credentials for the spoke account
- Creates a temporary AWS CLI profile `spoke-from-hub` with these credentials
- This allows the script to create resources in both accounts

#### Step 2: Hub Account - Create `HubAgentMetricsLambdaRole`
**What it creates:**
- IAM role that Lambda can assume (trust policy allows `lambda.amazonaws.com`)
- Attaches AWS managed policy `AWSLambdaBasicExecutionRole` (allows writing logs to CloudWatch)
- Adds inline policy `AssumeSpokeAgentMetricsRole` that grants `sts:AssumeRole` on the spoke metrics role

**Why:**
- Lambda needs an execution role to run
- Needs permission to assume a role in the spoke account (cross-account access)

**Wait period:**
- Waits up to 30 seconds for the hub role ARN to be visible in IAM (eventual consistency)
- The ARN must be available because it's used in the spoke role's trust policy

#### Step 3: Spoke Account - Create `SpokeAgentMetricsRole`
**What it creates:**
- IAM role that trusts the hub Lambda role ARN (allows that specific role to assume it)
- Adds inline policy with two permissions:
  - `bedrock-agentcore:ListAgentRuntimes` - to look up runtime ARN by name
  - `cloudwatch:GetMetricData` + `ListMetrics` - to query metrics

**Why:**
- The hub Lambda can't directly access spoke resources
- By assuming this role, Lambda gets temporary credentials scoped to spoke account
- Principle of least privilege: only grants the specific permissions needed

### Deployment Process

#### Step 1: Package Code
- Zips `lambda_function.py` into `function.zip`

#### Step 2: Create/Update Lambda Function
- If doesn't exist: creates new Lambda with Python 3.11 runtime, 60s timeout, 256MB memory
- If exists: updates the code, then waits 5s for code update to propagate

#### Step 3: Environment Variables (KMS Fix)
**The two-step update:**
1. Clears all environment variables first (`Variables={}`)
2. Waits 3s
3. Sets new environment variables

**Why the complexity:**
- Prevents issues with customer-managed KMS encryption from previous setups
- Clearing and recreating env vars removes any KMS encryption
- AWS uses default encryption instead (which Lambda role has access to automatically)

**Environment variables set:**
- `HUB_ACCOUNT_ID` - Hub AWS account ID
- `SPOKE_ACCOUNT_ID` - Spoke AWS account ID
- `SPOKE_ROLE_NAME` - Name of role to assume in spoke (SpokeAgentMetricsRole)
- `REGION` - AWS region
- `AGENT_RUNTIME_NAME` - Name of the AgentCore runtime to query
- `ENDPOINT_NAME` - Endpoint name dimension (usually DEFAULT)

### Lambda Execution Flow

When invoked:

#### Step 1: Assume Spoke Role
```
Hub Lambda (using HubAgentMetricsLambdaRole)
  → calls sts.assume_role()
  → gets temporary credentials for SpokeAgentMetricsRole
  → creates boto3 session with spoke credentials
```

#### Step 2: Look Up Runtime ARN
- Uses `bedrock-agentcore:ListAgentRuntimes` permission
- Paginates through all runtimes in spoke account
- Finds the one matching `AGENT_RUNTIME_NAME` env var
- Returns the full ARN

#### Step 3: Query CloudWatch Metrics
- Uses the runtime ARN as a dimension filter
- Queries `AWS/Bedrock-AgentCore` namespace for `Invocations` metric
- Filters by:
  - **Resource**: the runtime ARN
  - **Operation**: `InvokeAgentRuntime`
  - **Name**: `{agent_name}::{endpoint}` dimension
- Returns time series data (timestamp + value pairs)

## Setup

### Prerequisites
- `.env` file with required variables:
  ```bash
  HUB_ACCOUNT_ID=<your-hub-account-id>
  SPOKE_ACCOUNT_ID=<spoke-account-id>
  HUB_PROFILE=<aws-cli-profile-for-hub>
  SPOKE_ROLE_NAME=<existing-role-with-admin-access-in-spoke>
  REGION=us-west-2
  ```

### Installation

1. Create IAM roles:
```bash
./create_lambda_roles.sh
```

2. Deploy Lambda function:
```bash
./deploy_lamda.sh
```

3. Test:
```bash
./invoke_lambda.sh
```

## Expected Output

```json
{
  "statusCode": 200,
  "body": {
    "invocations": [
      {
        "timestamp": "2026-01-07T12:48:00+00:00",
        "value": 1.0
      },
      {
        "timestamp": "2026-01-07T12:52:00+00:00",
        "value": 1.0
      }
    ]
  }
}
```

## Troubleshooting

### KMS Access Denied
If you see KMS decrypt errors, the deploy script will automatically clear and recreate environment variables to remove KMS encryption.

### Access Denied on ListAgentRuntimes
Check that the spoke role has `bedrock-agentcore:ListAgentRuntimes` permission (not `bedrock-agentcore-control`).

### Role Already Exists
The `create_lambda_roles.sh` script is idempotent - it updates existing roles instead of failing.

## Metrics Available

The Lambda currently queries `Invocations` but can be extended to query:
- `Latency` - End-to-end request time
- `Duration` - Runtime processing time
- `Sessions` - Count of agent sessions
- `Errors` - Total failed requests
- `SystemErrors` - Infrastructure failures (5xx)
- `UserErrors` - Client errors (4xx)
- `Throttles` - Rate limit rejections
- `CPUUsed-vCPUHours` - vCPU consumption
- `MemoryUsed-GBHours` - Memory consumption
