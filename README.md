# AWS Holiday Helper

A two-hour AWS workshop app for finding gifts for real people. You add up to five people, what they
like, their favorite brands and stores, and a few hints. The app creates one Strands specialist
agent per person. A landing-page orchestrator chats with you and calls those specialists as tools.
Gift cards use real product links returned by retailer searches, with descriptions of 15 words or
fewer.

The workshop runs in your own AWS account. One CloudFormation template creates a Cognito sign-in,
a private EC2 server, a DynamoDB knowledge table and an HTTPS CloudFront link. No Bedrock
knowledge base, vector store or AgentCore Memory is required.

## Why there is no Bedrock knowledge base

A Bedrock KB is useful for retrieval over a large, unstructured document collection. It is not an
agent tool registry, and it cannot safely execute retailer integrations.

This app has at most five small recipient profiles and a handful of retailer adapters. Exact reads
are faster, cheaper and keep each person's facts isolated. The shared knowledge store holds:

- recipient profiles and their saved gift cards;
- declarative retailer search adapters and their agent instructions;
- no executable code. Agents may register a public retailer domain, but the only operation is a
site-restricted public web search.

Use a Bedrock KB later if you add a large library of unstructured buying guides or store policies.
Keep the recipient records and tool registry in the exact store.

## Workshop

| You want to | Read |
|---|---|
| Get ready before the session | [workshop/PREWORK.md](workshop/PREWORK.md) |
| Follow the two-hour lab | [workshop/ATTENDEE-GUIDE.md](workshop/ATTENDEE-GUIDE.md) |
| Present the two-hour lab | [workshop/RUN-OF-SHOW.md](workshop/RUN-OF-SHOW.md) |
| Understand the design | [docs/DESIGN.md](docs/DESIGN.md) |
| Call the API | [docs/API.md](docs/API.md) |

The attendee guide includes two discussion stops: how the model and shared knowledge fit together,
and how Strands agents call other agents as tools. Restock notifications are an optional student
challenge, not a built feature.

## Deploy to your AWS account

1. Complete the [prework](workshop/PREWORK.md), including Amazon Ergo access in US East (N. Virginia).
2. Publish the workshop image first, or get its URI from the presenter. The publisher workflow and
   `infra/publish-image.yaml` create the public ECR repository. The attendee template's `ImageUri`
   default points at `public.ecr.aws/e7p7k5g6/holiday-helper:2.0.0`; publish that tag or replace the
   value with the presenter's image.
3. In the CloudFormation console, create a stack from `infra/holiday-helper.yaml`. Enter your email
   and the image URI. Accept the IAM capability and submit.
4. When the stack reaches `CREATE_COMPLETE`, open the **HelperUrl** output. AWS emails a temporary
   password to the address you entered.

The stack uses US East (N. Virginia), US East (Ohio) or US West (Oregon). Delete it when finished:
the EC2 server and NAT gateway are billed by the hour. The DynamoDB table is deleted with the stack.

## Maintainer release checklist

One-time publishing setup:

1. Deploy `infra/publish-image.yaml` in `us-east-1`. It creates the public ECR repository and the
   GitHub OIDC role. If the account already has the GitHub OIDC provider, set
   `CreateGitHubOidcProvider=false`.
2. Save the `PublishRoleArn` output as the GitHub repository variable `HOLIDAY_HELPER_PUBLISH_ROLE_ARN`.
3. Confirm the repository is public and that `main` contains the workshop code and docs.

For each release:

1. Merge and test the release on `main`.
2. Push a new `v*` tag, for example `v2.0.0`. The publish workflow runs the tests, builds the arm64
   image, and pushes it to ECR Public. It refuses to overwrite an existing tag.
3. Copy the image URI and digest from the workflow summary. Set the `ImageUri` default in
   `infra/holiday-helper.yaml` to that exact URI, preferably pinned by digest. Commit and push the
   template change. The image does not contain the template, so this does not need another tag.
4. Deploy the template into a fresh AWS account. Run the complete attendee guide, including chat,
   real product links, and cleanup. Test each Region you advertise.

For repeatable sessions:

- Pre-provision attendee accounts and confirm Ergo answers in each one. New-account verification
  and EC2/CloudFront quotas can still block a stack.
- Keep a Tavily key ready if keyless search is rate-limited on the venue network.
- Re-run the full workshop after model, Region, pricing, or AWS console changes.
- Keep no secrets or attendee data in Git. Local data lives in `backend/data/`, which is ignored.

## Run it on your laptop

Sign in to AWS (`aws login`) and start the API in one terminal:

```bash
cd backend
uv sync
uv run python scripts/set_model.py bedrock
uv run python -m coach
```

Start the website in a second terminal, then open http://127.0.0.1:5173:

```bash
cd frontend
npm install
npm run dev
```

Local recipient data is stored in `backend/data/`. To use a free local model instead, pull one and
restart the backend:

```bash
ollama pull qwen3:4b-instruct
uv run python scripts/set_model.py ollama
```

Run the tests:

```bash
cd backend
uv run pytest

cd ../frontend
npm test
npm run typecheck
```

The local API has no login and listens on 127.0.0.1 only. Do not expose it directly. The hosted
stack requires Cognito on every user route and derives the user id from the verified access token.

## Clean up

Delete the CloudFormation stack. The helper's DynamoDB table and all recipient data go with it.
The repository also includes `infra/teardown.sh`, which deletes the stack, retries once and checks
for billable leftovers:

```bash
bash infra/teardown.sh --stack holiday-helper --region us-east-1
```

Licensed under MIT-0, see [LICENSE](LICENSE).