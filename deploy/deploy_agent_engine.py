"""
Deploy to Vertex AI Agent Engine.

  export GOOGLE_CLOUD_PROJECT=my-project
  export GOOGLE_CLOUD_LOCATION=europe-west2          # London, for UK data residency
  export STAGING_BUCKET=gs://my-project-agent-staging
  python -m deploy.deploy_agent_engine               # run from the project root

Check the current Agent Engine docs for config options before a production deploy.
"""

from __future__ import annotations

import os

import vertexai

from deploy.agent_engine_app import BillingDisputeApp

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "europe-west2")
MODEL = os.environ.get("AGENT_MODEL", "gemini-3.5-flash")


def main() -> None:
    app = BillingDisputeApp(model=MODEL)

    # 1. Smoke-test locally first (uses your gcloud application-default credentials)
    app.set_up()
    print(app.query(action="start", case={
        "case_id": "SMOKE-1", "account_id": "ACC-1", "case_date": "2026-12-06",
        "customer_message": "My bill is too high, the smart meter shows less."})["outcome"])

    # 2. Deploy
    client = vertexai.Client(project=PROJECT, location=LOCATION)
    remote = client.agent_engines.create(
        agent=BillingDisputeApp(model=MODEL),
        config={
            "display_name": "billing-dispute-agent",
            "staging_bucket": os.environ["STAGING_BUCKET"],
            "requirements": [
                "google-cloud-aiplatform[agent_engines,langchain]",
                "langgraph>=1.0", "langchain>=1.0", "langchain-google-genai>=4.0", "pydantic>=2.7",
            ],
            "extra_packages": ["billing_dispute_agent", "deploy"],
        },
    )
    print("Deployed:", remote.api_resource.name)


if __name__ == "__main__":
    main()
