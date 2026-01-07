#!/usr/bin/env python3
import boto3
import json
import os
import time
from datetime import datetime
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()

# Hub/spoke config
HUB_PROFILE = os.environ.get("HUB_PROFILE", "hub-me")
HUB_ACCOUNT_ID = os.environ.get("HUB_ACCOUNT_ID")
SPOKE_ACCOUNT_ID = os.environ.get("SPOKE_ACCOUNT_ID")
SPOKE_ROLE_NAME = os.environ.get("SPOKE_ROLE_NAME", "SpokeExecutionRole")
ROLE_SESSION_NAME = "me-spoke-session"
REGION = os.environ.get("REGION", "us-west-2")

# AgentCore runtime identifiers (what you provide)
AGENT_RUNTIME_NAME = os.environ.get("AGENT_RUNTIME_NAME", "my_agent_with_gateway")
ENDPOINT_NAME = os.environ.get("ENDPOINT_NAME", "DEFAULT")  # maps to Name dimension

# Metric window
START_TIME_ISO = os.environ.get("START_TIME", "2026-01-06T13:15:00+00:00")
END_TIME_ISO = os.environ.get("END_TIME", "2026-01-08T13:30:00+00:00")


def assume_spoke_session() -> boto3.Session:
    """Assume the spoke role and return a boto3 Session using that role."""
    base_session = boto3.Session(profile_name=HUB_PROFILE, region_name=REGION)
    sts = base_session.client("sts")

    ident = sts.get_caller_identity()
    print("Hub identity:")
    print(json.dumps(ident, indent=2, default=str))

    spoke_role_arn = f"arn:aws:iam::{SPOKE_ACCOUNT_ID}:role/{SPOKE_ROLE_NAME}"
    print(f"\nAssuming spoke role: {spoke_role_arn}")

    resp = sts.assume_role(
        RoleArn=spoke_role_arn,
        RoleSessionName=f"{ROLE_SESSION_NAME}-{int(time.time())}",
    )
    creds = resp["Credentials"]

    spoke_session = boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=REGION,
    )

    spoke_sts = spoke_session.client("sts")
    spoke_ident = spoke_sts.get_caller_identity()
    print("\nSpoke identity:")
    print(json.dumps(spoke_ident, indent=2, default=str))

    if spoke_ident["Account"] != SPOKE_ACCOUNT_ID:
        raise RuntimeError(
            f"Expected spoke account {SPOKE_ACCOUNT_ID}, "
            f"got {spoke_ident['Account']}"
        )

    return spoke_session


def get_runtime_arn_by_name(spoke_session: boto3.Session, runtime_name: str) -> str:
    """
    Use the Bedrock AgentCore control plane to resolve an AgentCore Runtime ARN
    from its runtime name.
    """
    client = spoke_session.client(
        "bedrock-agentcore-control", region_name=REGION
    )

    paginator = client.get_paginator("list_agent_runtimes")
    print(f"\nLooking up AgentCore runtime ARN for name '{runtime_name}' ...")

    for page in paginator.paginate():
        for rt in page.get("agentRuntimes", []):
            # Fields: agentRuntimeName, agentRuntimeId, agentRuntimeArn, etc.[web:120][web:135]
            if rt["agentRuntimeName"] == runtime_name:
                arn = rt["agentRuntimeArn"]
                print(f"Found runtime ARN: {arn}")
                return arn

    raise RuntimeError(f"Runtime with name '{runtime_name}' not found")


def get_invocations_metric(
    spoke_session: boto3.Session, runtime_arn: str, agent_runtime_name: str, endpoint_name: str
):
    """
    Query CloudWatch GetMetricData for Invocations for a specific AgentCore runtime.
    """
    cw = spoke_session.client("cloudwatch", region_name=REGION)

    start_time = datetime.fromisoformat(START_TIME_ISO)
    end_time = datetime.fromisoformat(END_TIME_ISO)

    name_dim = f"{agent_runtime_name}::{endpoint_name}"

    print(
        f"\nQuerying Invocations metric for runtime ARN:\n"
        f"  {runtime_arn}\n"
        f"Name dimension: {name_dim}\n"
        f"Window: {start_time.isoformat()} -> {end_time.isoformat()}"
    )

    try:
        response = cw.get_metric_data(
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
                                    "Value": runtime_arn,
                                },
                                {
                                    "Name": "Operation",
                                    "Value": "InvokeAgentRuntime",
                                },
                                {
                                    "Name": "Name",
                                    "Value": name_dim,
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
        raise

    results = response.get("MetricDataResults", [])
    print("\nRaw MetricDataResults:")
    print(json.dumps(results, indent=2, default=str))

    # Pretty-print time series
    for result in results:
        if result["Id"] == "invocations":
            print("\nInvocations time series (sorted by timestamp):")
            points = sorted(
                zip(result.get("Timestamps", []), result.get("Values", [])),
                key=lambda tv: tv[0],
            )
            for ts, value in points:
                print(f"{ts.isoformat()} -> {value}")

    return results


def main():
    spoke_session = assume_spoke_session()
    runtime_arn = get_runtime_arn_by_name(spoke_session, AGENT_RUNTIME_NAME)
    get_invocations_metric(
        spoke_session,
        runtime_arn=runtime_arn,
        agent_runtime_name=AGENT_RUNTIME_NAME,
        endpoint_name=ENDPOINT_NAME,
    )


if __name__ == "__main__":
    main()