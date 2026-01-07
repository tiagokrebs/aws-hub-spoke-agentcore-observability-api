import boto3
from datetime import datetime

# CloudWatch client in the same region as your AgentCore runtime
cloudwatch = boto3.client("cloudwatch", region_name="us-west-2")

response = cloudwatch.get_metric_data(
    StartTime=datetime.fromisoformat("2026-01-06T13:15:00+00:00"),
    EndTime=datetime.fromisoformat("2026-01-08T13:30:00+00:00"),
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