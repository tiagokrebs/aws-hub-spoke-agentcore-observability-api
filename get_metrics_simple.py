import boto3
from datetime import datetime, timedelta, timezone

# CloudWatch client in the same region as your AgentCore runtime
cloudwatch = boto3.client("cloudwatch", region_name="us-west-2")

# Last 7 days
end_time = datetime.now(timezone.utc)
start_time = end_time - timedelta(days=7)

print(f"Querying metrics from {start_time.isoformat()} to {end_time.isoformat()}")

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
                            "Value": "arn:aws:bedrock-agentcore:us-west-2:445876755019:runtime/my_agent_with_gateway-xVQe1a2Zw0",
                        },
                        {
                            "Name": "Operation",
                            "Value": "InvokeAgentRuntime",
                        },
                        {
                            "Name": "Name",
                            "Value": "my_agent_with_gateway::DEFAULT",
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

# Pretty-print timestamps and values for the "invocations" series
for result in response.get("MetricDataResults", []):
    if result["Id"] == "invocations":
        print(f"Metric: {result.get('Label', 'Invocations')}")
        for ts, value in zip(result.get("Timestamps", []), result.get("Values", [])):
            print(f"{ts.isoformat()} -> {value}")