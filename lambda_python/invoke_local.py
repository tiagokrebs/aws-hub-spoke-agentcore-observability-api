#!/usr/bin/env python3
"""
Run the Lambda function locally for testing without deploying to AWS.
Uses your local AWS credentials (HUB_PROFILE) to execute the Lambda logic.
"""
import json
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Import the Lambda function
from lambda_function import lambda_handler

def main():
    # Default event payload
    event = {
        "agentRuntimeName": "my_agent_with_gateway",
        "endpointName": "DEFAULT"
    }

    # Allow overriding via command line args
    if len(sys.argv) > 1:
        event["agentRuntimeName"] = sys.argv[1]
    if len(sys.argv) > 2:
        event["endpointName"] = sys.argv[2]

    print(f"Running Lambda locally with event:")
    print(json.dumps(event, indent=2))
    print("\n" + "="*60 + "\n")

    # Mock context object (Lambda provides this, we fake it)
    class MockContext:
        function_name = "HubAgentMetricsLambda-Local"
        function_version = "$LATEST"
        invoked_function_arn = "arn:aws:lambda:local:000000000000:function:local"
        memory_limit_in_mb = 256
        aws_request_id = "local-test-request-id"
        log_group_name = "/aws/lambda/local"
        log_stream_name = "local-test-stream"

        def get_remaining_time_in_millis(self):
            return 60000

    # Execute the Lambda handler
    try:
        response = lambda_handler(event, MockContext())

        print("\n" + "="*60)
        print("\nLambda Response:")
        print(json.dumps(response, indent=2))

        # Parse and display body if present
        if "body" in response:
            body = json.loads(response["body"])
            print("\n=== Parsed Body ===")
            print(json.dumps(body, indent=2))

    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
