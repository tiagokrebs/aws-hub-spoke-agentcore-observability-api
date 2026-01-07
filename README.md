# aws-hub-spoke-agentcore-observability-api

1. Make sure AgentCore Observability is enable. Transaction Search, Spans, all the good stuff

2. Known which namespaces and dimensions to query
- Runtime Metrics: `Bedrock-AgentCore`
- QTEL/Custom Metrics: `bedrock-agentcore`
- Typically filter by: `AgentId`, `AgentAliasId`, `Operation`, `Method`, `Protocol` for Gateway-level Metrics
- Session/Trace-related dimensions when drilling down into spans and traces. Via X-Ray/Transaction Search rather then Metrics

Get Namespaces
```bash
aws cloudwatch list-metrics --region us-west-2 --query 'Metrics[].Namespace' --output text | tr '\t' '\n' | sort -u # | grep -i bedrock

aws cloudwatch list-metrics --region us-west-2 | grep -i bedrock

aws logs describe-log-groups --region us-west-2 --log-group-name-prefix "/aws/bedrock-agentcore"
```

3. Test with CLI
```
# Get available metric for the Runtime/Agent
aws cloudwatch list-metrics \
  --region us-west-2 \
  --namespace "AWS/Bedrock-AgentCore" \
  --dimensions Name=Resource,Value=arn:aws:bedrock-agentcore:us-west-2:445876755019:runtime/my_agent_with_gateway-xVQe1a2Zw0 \
  --no-cli-pager

# Get a Metric Data
aws cloudwatch get-metric-data \
  --region us-west-2 \
  --start-time "2026-01-06T13:15:00Z" \
  --end-time   "2026-01-08T13:30:00Z" \
  --metric-data-queries '[
    {
      "Id": "invocations",
      "MetricStat": {
        "Metric": {
          "Namespace": "AWS/Bedrock-AgentCore",
          "MetricName": "Invocations",
          "Dimensions": [
            {
              "Name": "Resource",
              "Value": "arn:aws:bedrock-agentcore:us-west-2:445876755019:runtime/my_agent_with_gateway-xVQe1a2Zw0"
            },
            {
              "Name": "Operation",
              "Value": "InvokeAgentRuntime"
            },
            {
              "Name": "Name",
              "Value": "my_agent_with_gateway::DEFAULT"
            }
          ]
        },
        "Period": 60,
        "Stat": "Sum"
      },
      "ReturnData": true
    }
  ]'
```

4. Current most common Metrics available are
- `Invocations` – Number of requests sent to this runtime/agent in the selected time window.[conversation_history:1]
- `Latency` – End‑to‑end time from when a request is received until a response is returned (client‑visible latency). [conversation_history:1]
- `Duration` – Time the runtime spends executing the agent logic for a request (processing time inside the runtime). [conversation_history:1]
- `Sessions` – Count of agent sessions started through this runtime, often corresponding to distinct conversational sessions. [conversation_history:1]
- `Errors` – Total number of failed requests, including both system and user errors. [conversation_history:1]
- `SystemErrors` – Failures caused by internal or infrastructure issues (for example 5xx‑style errors). [conversation_history:1]
- `UserErrors` – Failures caused by invalid input, authentication/authorization, or other client‑side problems (4xx‑style errors). [conversation_history:1]
- `Throttles` – Number of requests rejected due to throttling or exceeding configured limits/quotas. [conversation_history:1]
- `CPUUsed-vCPUHours` – Amount of vCPU time consumed by this runtime, measured in vCPU‑hours, useful for cost and capacity tracking. [conversation_history:1]
- `MemoryUsed-GBHours` – Amount of memory consumed by this runtime, measured in gigabyte‑hours, also useful for cost and capacity tracking. [conversation_history:1]

## Using Boto3

Simple
```
uv run python get_metrics.py
```

Hub get Runtime/Agent Metrics from Spoke using ARN
```
uv run python get_metrics_from_spoke.py
```

Hub get Runtime/Agent Metrics from Spoke using Agent name (Resolves the ARN then get the Metric data)
```
uv run python get_metrics_from_spoke_by_agent_name.py
```