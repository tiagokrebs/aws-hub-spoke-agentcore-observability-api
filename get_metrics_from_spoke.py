#!/usr/bin/env python3
import boto3
import json
import time
import os
from datetime import datetime
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()

HUB_ACCOUNT_ID = os.environ.get("HUB_ACCOUNT_ID")
SPOKE_ACCOUNT_ID = os.environ.get("SPOKE_ACCOUNT_ID")
SPOKE_ROLE_NAME = os.environ.get("SPOKE_ROLE_NAME", "SpokeExecutionRole")
ROLE_SESSION_NAME = "me-spoke-session"
REGION = os.environ.get("REGION", "us-west-2")
HUB_PROFILE = os.environ.get("HUB_PROFILE", "hub-me")

# AgentCore runtime info in the spoke
RUNTIME_ARN = "arn:aws:bedrock-agentcore:us-west-2:445876755019:runtime/my_agent_with_gateway-xVQe1a2Zw0"
RUNTIME_NAME_DIM = "my_agent_with_gateway::DEFAULT"

def main():
    # 1) Base session in hub account
    base_session = boto3.Session(profile_name=HUB_PROFILE, region_name=REGION)
    sts = base_session.client("sts")

    print("Step 1: Who am I with base creds?")
    ident = sts.get_caller_identity()
    print(json.dumps(ident, indent=2, default=str))

    # 2) Assume role into spoke
    spoke_role_arn = f"arn:aws:iam::{SPOKE_ACCOUNT_ID}:role/{SPOKE_ROLE_NAME}"
    print(f"\nStep 2: Assuming role {spoke_role_arn} ...")

    try:
        resp = sts.assume_role(
            RoleArn=spoke_role_arn,
            RoleSessionName=f"{ROLE_SESSION_NAME}-{int(time.time())}",
        )
    except ClientError as e:
        print(f"assume_role failed: {e}")
        return

    creds = resp["Credentials"]

    # 3) Spoke session using temporary creds
    spoke_session = boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=REGION,
    )

    spoke_sts = spoke_session.client("sts")
    print("\nStep 3: Who am I with spoke session creds?")
    spoke_ident = spoke_sts.get_caller_identity()
    print(json.dumps(spoke_ident, indent=2, default=str))

    if spoke_ident["Account"] != SPOKE_ACCOUNT_ID:
        print(f"ERROR: expected account {SPOKE_ACCOUNT_ID}, got {spoke_ident['Account']}")
        return

    # 4) Use spoke session to query CloudWatch metrics for the AgentCore runtime
    print(f"\nStep 4: Getting Invocations for runtime {RUNTIME_ARN} in spoke account {SPOKE_ACCOUNT_ID} ({REGION}) ...")

    cloudwatch = spoke_session.client("cloudwatch", region_name=REGION)

    # Same window as your CLI example
    start_time = datetime.fromisoformat("2026-01-06T13:15:00+00:00")
    end_time = datetime.fromisoformat("2026-01-08T13:30:00+00:00")

    try:
        response = cloudwatch.get_metric_data(
            StartTime=start_time,
            EndTime=end_time,
            MetricDataQueries=[
                {
                    "Id": "invocations",
                    "MetricStat": {
                        "Metric": {
                            "Namespace": "AWS/Bedrock-AgentCore",
                            "MetricName": "Invocations",
                            "Dimensions": [
                                {
                                    "Name": "Resource",
                                    "Value": RUNTIME_ARN,
                                },
                                {
                                    "Name": "Operation",
                                    "Value": "InvokeAgentRuntime",
                                },
                                {
                                    "Name": "Name",
                                    "Value": RUNTIME_NAME_DIM,
                                },
                            ],
                        },
                        "Period": 60,
                        "Stat": "Sum",
                    },
                    "ReturnData": True,
                }
            ],
        )
    except ClientError as e:
        print(f"get_metric_data failed: {e}")
        return

    # 5) Print the metric data series
    print("\nMetricDataResults:")
    print(json.dumps(response.get("MetricDataResults", []), indent=2, default=str))

    # Optional: pretty-print timestamps/values for quick inspection
    for result in response.get("MetricDataResults", []):
        if result["Id"] == "invocations":
            print("\nInvocations time series:")
            for ts, value in sorted(
                zip(result.get("Timestamps", []), result.get("Values", [])),
                key=lambda tv: tv[0],
            ):
                print(f"{ts.isoformat()} -> {value}")

if __name__ == "__main__":
    main()