"""Start the API: uv run python -m coach."""

from __future__ import annotations

import os

import uvicorn

from .config import get_settings
from .llm import model_label, model_status


def main() -> None:
    settings = get_settings()
    port = int(os.environ.get("COACH_PORT", "8000"))
    status = model_status(settings)  # Bedrock: one tiny real call, the only proof the account can use it
    if settings.provider == "bedrock":
        where = f"{model_label(status['model'])} on Amazon Bedrock ({status['model']}, {settings.aws_region})"
    else:
        how = ", auto: best model you have pulled" if settings.model_id == "auto" else ""
        where = f"{status['model']} on this computer (Ollama{how})"
    print(f"AWS Holiday Helper API  ->  http://127.0.0.1:{port}/api/health")
    print(f"  model:  {where}")
    if not status["model_ready"]:
        print(f"  WARNING: {status['detail']}")
    if settings.knowledge_backend == "dynamodb":
        print(f"  knowledge: DynamoDB table {settings.knowledge_table} ({settings.aws_region})")
    else:
        print(f"  knowledge: local JSON files in {settings.data_dir}")
    if not settings.web_search:
        print("  web search: off (COACH_WEB_SEARCH=off)")
    else:
        provider = "Tavily" if settings.tavily_api_key else "ddgs, no key needed"
        print(f"  web search: {provider} (COACH_WEB_SEARCH=off disables it)")
    if settings.auth == "cognito":
        print(f"  sign-in: Cognito user pool {settings.cognito_pool_id}")
    if settings.static_dir:
        print(f"  website: {settings.static_dir}")
    # Loopback by default: without COACH_AUTH=cognito the API has no sign-in. The CloudFormation
    # stack binds to the instance's private address, behind CloudFront and a security group.
    uvicorn.run("coach.api:create_app", factory=True, host=settings.host, port=port, log_level="info")


if __name__ == "__main__":
    main()