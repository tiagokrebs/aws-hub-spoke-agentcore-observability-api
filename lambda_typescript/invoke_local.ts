#!/usr/bin/env node
/**
 * Run the Lambda function locally for testing without deploying to AWS.
 * Uses your local AWS credentials (HUB_PROFILE) to execute the Lambda logic.
 */

// tsx --env-file loads .env before this script runs
// Set AWS profile from .env
if (process.env.HUB_PROFILE) {
  process.env.AWS_PROFILE = process.env.HUB_PROFILE;
}

import { handler } from './src/index';

// Mock Lambda context
const mockContext = {
  callbackWaitsForEmptyEventLoop: true,
  functionName: 'HubAgentMetricsLambdaTS-Local',
  functionVersion: '$LATEST',
  invokedFunctionArn: 'arn:aws:lambda:local:000000000000:function:local',
  memoryLimitInMB: '256',
  awsRequestId: 'local-test-request-id',
  logGroupName: '/aws/lambda/local',
  logStreamName: 'local-test-stream',
  getRemainingTimeInMillis: () => 60000,
  done: () => {},
  fail: () => {},
  succeed: () => {}
};

async function main() {
  // Default event payload
  const event = {
    agentRuntimeName: process.argv[2] || 'my_agent_with_gateway',
    endpointName: process.argv[3] || 'DEFAULT'
  };

  console.log('Running Lambda locally with event:');
  console.log(JSON.stringify(event, null, 2));
  console.log('\n' + '='.repeat(60) + '\n');

  try {
    const response = await handler(event, mockContext as any);

    console.log('\n' + '='.repeat(60));
    console.log('\nLambda Response:');
    console.log(JSON.stringify(response, null, 2));

    // Parse and display body if present
    if (response.body) {
      const body = JSON.parse(response.body);
      console.log('\n=== Parsed Body ===');
      console.log(JSON.stringify(body, null, 2));
    }
  } catch (error) {
    console.error('\nERROR:', error);
    process.exit(1);
  }
}

main();
