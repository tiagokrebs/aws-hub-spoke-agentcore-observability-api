import { STSClient, AssumeRoleCommand, GetCallerIdentityCommand } from "@aws-sdk/client-sts";
import { CloudWatchClient, GetMetricDataCommand } from "@aws-sdk/client-cloudwatch";
import { BedrockAgentCoreControlClient, paginateListAgentRuntimes } from "@aws-sdk/client-bedrock-agentcore-control";
import { Context } from "aws-lambda";

const HUB_ACCOUNT_ID = process.env.HUB_ACCOUNT_ID;
const SPOKE_ACCOUNT_ID = process.env.SPOKE_ACCOUNT_ID!;
const SPOKE_ROLE_NAME = process.env.SPOKE_ROLE_NAME || "SpokeAgentMetricsRole";
const ROLE_SESSION_NAME = "hub-lambda-to-spoke-session";
const REGION = process.env.REGION || "us-west-2";

const AGENT_RUNTIME_NAME = process.env.AGENT_RUNTIME_NAME || "my_agent_with_gateway";
const ENDPOINT_NAME = process.env.ENDPOINT_NAME || "DEFAULT";

const START_TIME_ISO = process.env.START_TIME || "2026-01-06T13:15:00+00:00";
const END_TIME_ISO = process.env.END_TIME || "2026-01-08T13:30:00+00:00";

interface SpokeCredentials {
  accessKeyId: string;
  secretAccessKey: string;
  sessionToken: string;
}

async function assumeSpokeRole(): Promise<SpokeCredentials> {
  const stsClient = new STSClient({ region: REGION });

  // Show hub identity
  const identityCommand = new GetCallerIdentityCommand({});
  const identity = await stsClient.send(identityCommand);
  console.log("Hub (Lambda) identity:");
  console.log(JSON.stringify(identity, null, 2));

  const spokeRoleArn = `arn:aws:iam::${SPOKE_ACCOUNT_ID}:role/${SPOKE_ROLE_NAME}`;
  console.log(`\nAssuming spoke role: ${spokeRoleArn}`);

  const assumeRoleCommand = new AssumeRoleCommand({
    RoleArn: spokeRoleArn,
    RoleSessionName: `${ROLE_SESSION_NAME}-${Date.now()}`,
  });

  const assumeRoleResponse = await stsClient.send(assumeRoleCommand);
  const creds = assumeRoleResponse.Credentials!;

  // Verify spoke identity
  const spokeStsClient = new STSClient({
    region: REGION,
    credentials: {
      accessKeyId: creds.AccessKeyId!,
      secretAccessKey: creds.SecretAccessKey!,
      sessionToken: creds.SessionToken!,
    },
  });

  const spokeIdentity = await spokeStsClient.send(identityCommand);
  console.log("\nSpoke identity:");
  console.log(JSON.stringify(spokeIdentity, null, 2));

  if (spokeIdentity.Account !== SPOKE_ACCOUNT_ID) {
    throw new Error(
      `Expected spoke account ${SPOKE_ACCOUNT_ID}, got ${spokeIdentity.Account}`
    );
  }

  return {
    accessKeyId: creds.AccessKeyId!,
    secretAccessKey: creds.SecretAccessKey!,
    sessionToken: creds.SessionToken!,
  };
}

async function getRuntimeArnByName(
  credentials: SpokeCredentials,
  runtimeName: string
): Promise<string> {
  const client = new BedrockAgentCoreControlClient({
    region: REGION,
    credentials,
  });

  console.log(`\nLooking up AgentCore runtime ARN for name '${runtimeName}' ...`);

  const paginator = paginateListAgentRuntimes({ client }, {});

  for await (const page of paginator) {
    for (const runtime of page.agentRuntimes || []) {
      if (runtime.agentRuntimeName === runtimeName) {
        const arn = runtime.agentRuntimeArn!;
        console.log(`Found runtime ARN: ${arn}`);
        return arn;
      }
    }
  }

  throw new Error(`Runtime with name '${runtimeName}' not found`);
}

async function getInvocationsMetric(
  credentials: SpokeCredentials,
  runtimeArn: string,
  agentRuntimeName: string,
  endpointName: string
): Promise<Array<{ timestamp: string; value: number }>> {
  const cwClient = new CloudWatchClient({
    region: REGION,
    credentials,
  });

  const startTime = new Date(START_TIME_ISO);
  const endTime = new Date(END_TIME_ISO);
  const nameDim = `${agentRuntimeName}::${endpointName}`;

  console.log(
    `\nQuerying Invocations metric for runtime ARN:\n  ${runtimeArn}\n` +
    `Name dimension: ${nameDim}\n` +
    `Window: ${startTime.toISOString()} -> ${endTime.toISOString()}`
  );

  const command = new GetMetricDataCommand({
    StartTime: startTime,
    EndTime: endTime,
    MetricDataQueries: [
      {
        Id: "invocations",
        MetricStat: {
          Metric: {
            Namespace: "AWS/Bedrock-AgentCore",
            MetricName: "Invocations",
            Dimensions: [
              { Name: "Resource", Value: runtimeArn },
              { Name: "Operation", Value: "InvokeAgentRuntime" },
              { Name: "Name", Value: nameDim },
            ],
          },
          Period: 60,
          Stat: "Sum",
        },
        ReturnData: true,
      },
    ],
  });

  const response = await cwClient.send(command);
  const results = response.MetricDataResults || [];

  console.log("\nRaw MetricDataResults:");
  console.log(JSON.stringify(results, null, 2));

  const series: Array<{ timestamp: string; value: number }> = [];

  for (const result of results) {
    if (result.Id === "invocations") {
      const timestamps = result.Timestamps || [];
      const values = result.Values || [];

      const points = timestamps
        .map((ts, idx) => ({ ts, value: values[idx] }))
        .sort((a, b) => a.ts.getTime() - b.ts.getTime());

      for (const point of points) {
        console.log(`${point.ts.toISOString()} -> ${point.value}`);
        series.push({
          timestamp: point.ts.toISOString(),
          value: point.value,
        });
      }
    }
  }

  return series;
}

export async function handler(event: any, context: Context) {
  // Allow runtime name override from event payload
  const agentRuntimeName = event.agentRuntimeName || AGENT_RUNTIME_NAME;
  const endpointName = event.endpointName || ENDPOINT_NAME;

  const credentials = await assumeSpokeRole();
  const runtimeArn = await getRuntimeArnByName(credentials, agentRuntimeName);
  const series = await getInvocationsMetric(credentials, runtimeArn, agentRuntimeName, endpointName);

  return {
    statusCode: 200,
    body: JSON.stringify({ invocations: series }),
  };
}
