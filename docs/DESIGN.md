# AWS Holiday Helper: design

AWS Holiday Helper is a workshop application for finding gifts for up to five real people. It uses
Strands Agents with Amazon Ergo 1.0 on Amazon Bedrock, a React website, and a small shared
knowledge store. The hosted version runs in the attendee's own account.

## Architecture

```text
 Browser (React)                         Private EC2, no public IP
   |  HTTPS + SSE                         FastAPI + built React site
   v                                      |
 CloudFront -- VPC origin, HTTP 8000 --->  +-- knowledge.py
   |                                      |    local JSON | DynamoDB
 Cognito access token                     +-- agents.py
                                          |    orchestrator
                                          |      +-- recipient agent: Maya
                                          |      +-- recipient agent: Alex
                                          |      +-- ... up to five
                                          +-- search.py -> public web search
                                          +-- Bedrock -> Amazon Ergo 1.0
```

CloudFormation creates the table, server, sign-in and HTTPS link. It does not create a Bedrock
knowledge base or an AgentCore Memory. The application creates its logical knowledge store on the
first read or write: a local JSON file on a laptop, or one DynamoDB item per signed-in user in the
hosted stack.

## The model and the knowledge store are different things

The model writes text and decides which tool to call. It is not the system of record.

The knowledge store holds exact JSON:

| Data | Why exact storage fits |
|---|---|
| Recipient profiles | At most five small records, each with strict user isolation |
| Gift ideas | Stable cards with known product URLs and recipient ids |
| Retailer adapters | Structured domains, query prefixes, product path checks and instructions |

A Bedrock knowledge base would turn source documents into chunks and embeddings in a vector
store, then retrieve similar chunks at query time. That is useful for a large document library.
It is unnecessary for five small profiles. It also does not execute tools. For this workshop,
exact reads are cheaper, faster, deterministic and easier to explain.

Add a Bedrock KB later if students add hundreds of pages of unstructured store policies or buying
guides. Keep recipient facts and the tool registry in the exact store.

## Retailer integrations are data, not generated code

An `Integration` contains a public DNS domain, a search query prefix, product path hints and a
short instruction for agents. The app seeds Amazon, Target, Walmart and Etsy adapters. The agent
may register another public retailer with `register_retailer`.

The safety boundary is deliberate:

- there is no `code` field and no dynamic Python execution;
- registration accepts a DNS name, not a URL, IP address, local host or path;
- the only operation is public web search through the configured search provider;
- search results must be HTTPS and match the adapter's domain;
- built-in adapters also require a product-page path such as `/dp/`, `/p/`, `/ip/` or `/listing/`;
- the app never fetches a product page on the server, so a model cannot turn the tool into an
  arbitrary HTTP client.

Students can add a store by changing a declarative manifest rather than writing a new agent.

## One specialist agent per person

`build_orchestrator()` loads the recipient list and creates one Strands `Agent` for each person.
Each specialist has:

- a system prompt containing only that person's likes, brands, stores and hints;
- a `search_retailer` tool bound to that recipient;
- the safe registry tools;
- no tools that can read another recipient's profile.

The orchestrator receives those agents through `Agent.as_tool()`. Its tool names are
`shop_for_<recipient_id>`. For a question about one person it calls one specialist. For a request
about everyone it calls each relevant specialist and combines the answers.

The browser's SSE stream reports the specialist tool calls as chips. Product sources observed by
all specialists are returned as a `sources` event.

## Real product cards

Product cards never use a model-written URL.

```text
specialist calls search_retailer
  -> site-restricted public search
  -> HTTPS + retailer domain + product path checks
  -> RunLog records each observed URL with a source_index
  -> structured extraction selects source indexes and writes <=15 words
  -> code builds the card from the observed URL
```

If extraction fails or selects an invalid index, the fallback uses the observed search results
directly. It still never invents a URL. If search is unavailable or returns no matching product
pages, the card list stays empty and the UI says so.

The 15-word limit is enforced in Python after model output. The model's description is only text;
the URL, retailer and source title come from the search result.

## Setup and chat flows

1. The user adds one to five people in the setup form.
2. `PUT /api/users/{user_id}/recipients` replaces the recipient list with stable ids.
3. `POST /api/users/{user_id}/ideas` runs the selected specialists and streams one `ideas` event
   per person. The UI groups those cards under the matching person.
4. The landing chat sends a message to the orchestrator. It calls recipient agents as tools and
   streams text, tool events and source links.
5. Chat history is session-local and bounded to 20 messages. There is no long-term memory claim.

## Hosted security

- The browser signs in through the stack's Cognito user pool. There is no public sign-up.
- Every user route verifies the access token's signature, issuer, expiry, token use and app client.
  The user id comes from the token, never from a request body.
- CloudFront is the only public entry point. The EC2 instance has no public IP.
- The container uses host networking for the instance role's IMDSv2 credentials. The app binds the
  instance's private IP, not `0.0.0.0`; the security group only allows CloudFront's origin-facing
  prefix list on port 8000.
- The instance role can invoke Bedrock and read/write only its own DynamoDB table.
- Recipient data is not sent to the search provider. Only the agent's product query is searched.
- Daily hosted caps limit gift searches and chat messages per user.

## Cost shape

Per use: Bedrock tokens and public web search. The hosted stack also runs a small EC2 instance and
a NAT gateway by the hour, plus CloudFront. DynamoDB is on demand and tiny. Delete the stack after
the workshop. No OpenSearch collection, Aurora cluster, S3 vector bucket or AgentCore Memory is
created.

## Restock notifications: student challenge

Restock notifications are intentionally absent. A student can add a scheduled poller, a product
stock adapter, a per-user subscription table and a browser notification channel. A safe design
uses allowlisted retailer APIs, idempotent events, backoff and explicit user opt-in. Do not scrape
sites that prohibit it, and do not put retailer credentials in the browser.