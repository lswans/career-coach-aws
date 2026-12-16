# AWS Holiday Helper: presenter run of show

A two-hour session for developers who know basic AWS but are new to agents. The attendee guide has
the exact clicks and commands. This page is the timing, preparation, and fallback plan.

## Maintainer preparation, at least one day early

- [ ] Publish the image and pin its URI or digest in `infra/holiday-helper.yaml`.
- [ ] Deploy the attendee stack into a fresh account. Run the whole attendee guide.
- [ ] Confirm Ergo answers in every Region you will advertise.
- [ ] Confirm the stack can create its EC2 instance, NAT gateway, Elastic IP, and CloudFront VPC
      origin within the account's quotas.
- [ ] Test keyless product search from a shared network. Bring a Tavily key as a fallback.
- [ ] Prepare one gift list with two people. Five people is supported but makes a slower demo.
- [ ] Open the CloudFormation template, the attendee guide, and the app in separate tabs.
- [ ] Print or bookmark the cleanup command. Every attendee stack must be deleted the same day.
- [ ] If attendees bring new AWS accounts, send `workshop/PREWORK.md` at least one day early.

No attendee needs a long-term Bedrock API key. The EC2 instance uses its IAM role.

## 0-10 min: start the deployment first

Have everyone clone the repository and start the CloudFormation stack before any lecture. The
stack takes about 20 minutes. Use that wait for the first discussion.

Say: "The model is not the database. We will see where the facts and tools actually live."

Watch for:

- wrong Region;
- an unpublished or mistyped image URI;
- missing IAM acknowledgement;
- a new account that cannot create the network or server.

If one attendee's stack fails, pair them with a neighbor while you diagnose. Do not hold the room
for a single account.

## 10-25 min, STOP 1: model and knowledge

Draw three boxes: model, exact knowledge store, tools. Ask where a recipient's favorite brand
should live. The answer is the exact store, not the model's weights.

Explain a Bedrock KB in one minute: S3 source documents, chunks and embeddings, then a vector
store such as S3 Vectors. Retrieval returns relevant chunks. A KB does not execute retailer tools.

Then explain why this app uses JSON in DynamoDB or a local file: at most five small profiles and a
handful of adapters. Exact reads are cheaper and keep each person's facts separate.

Check: ask attendees to point at the table in the CloudFormation resources. They should find
`KnowledgeTable`.

## 25-40 min: add people and generate cards

Use the sample people from `sample-data/people.json` if an attendee wants a fast start. Otherwise
use two real people with specific interests. "Pottery and tea" works better than "nice things."

Say: "Each card is a separate specialist. Saving the list is what creates those agents."

Watch for:

- a card with no products: add a more specific interest or store, then retry;
- keyless search rate limits: use the Tavily key or wait a minute;
- a store not in the registry: use a real public domain and show the safe registration path.

## 40-55 min: code tour

Open `backend/coach/agents.py` and show three functions in order:

1. `recipient_prompt()`: one person's facts only.
2. `build_orchestrator()`: one specialist per recipient, added with `as_tool()`.
3. `product_url_allowed()` and `extract_gift_ideas()`: the model cannot invent a card URL.

Then open `backend/coach/knowledge.py`. Show the small store interface and the local/DynamoDB
implementations. The important point is that an integration is data, not generated code.

## 55-75 min, STOP 2: subagents as tools

Ask the chat: "Find a gift for Maya." Then ask it to compare ideas for everyone.

Explain the loop:

```text
User -> orchestrator -> specialist tool -> retailer search -> specialist -> orchestrator -> user
```

Point out the tool chips in the UI. The orchestrator does not read every recipient's private
profile. Each specialist gets only its own prompt. The code shares observed product links through
the run log.

## 75-95 min: guided exploration

Let attendees try:

- a budget constraint from a person's hints;
- a comparison across two people;
- a public store that is not in the registry.

For the store request, give both a name and a domain. The agent can register a declarative search
adapter. It cannot add Python, execute a shell command, or fetch an arbitrary URL.

If time is short, skip the third prompt and move to cleanup. Do not run long gift searches for all
five people at once on a slow network.

## 95-110 min: optional challenges

Offer the restock-notification challenge to advanced attendees. A complete design needs a
schedule, stock feed, subscriptions, deduplication, backoff, and a notification channel. There is
no restock code in the app on purpose.

Smaller challenges are in the attendee guide: change a prompt, add a retailer manifest, or add a
test for recipient isolation.

## 110-120 min: clean up and close

Start cleanup at minute 110. Do not leave it as homework. The EC2 instance and NAT gateway bill by
the hour until the stack is gone.

```bash
bash infra/teardown.sh --stack holiday-helper --region us-east-1
```

Ask every attendee to confirm that the stack disappeared. If they used another Region, use that
Region in the command.

Close with the two ideas:

- Models choose actions; exact stores hold facts.
- Agents can call agents, and code must constrain the tools they use.

## Presenter fallbacks

| Problem | Fast path |
|---|---|
| Image pull failure | Use the presenter's known image URI and recreate the stack |
| Ergo access failure | Pair the attendee with someone whose account works |
| Search rate limit | Use the Tavily key, or show the code path with the saved sample data |
| Slow stack creation | Continue the concept stops; the demo catches up later |
| Chat calls the wrong person | Check the recipient names, then use the exact name in the prompt |
| Cleanup failure | Use `skills/teardown/SKILL.md` and check the failed resource |

Never ask attendees to share AWS credentials, temporary passwords, or API keys in chat.