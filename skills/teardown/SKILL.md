---
name: holiday-helper-teardown
description: Delete an AWS Holiday Helper workshop stack from your own AWS account and confirm nothing billable is left. Use when someone says "tear down", "clean up", "delete my helper" or "stop the billing", when infra/teardown.sh cannot run, or when a stack delete ends in DELETE_FAILED.
---

# AWS Holiday Helper teardown

The workshop stack (`infra/holiday-helper.yaml`) creates a server and NAT gateway that are billed by
the hour, so delete it when the workshop is over. Deleting the stack removes everything it created,
including the DynamoDB knowledge table and all recipient data. That cannot be undone.

The quick way is the script. Open AWS CloudShell in the stack's region and run:

```bash
curl -fsSLO https://raw.githubusercontent.com/lswans/career-coach-aws/main/infra/teardown.sh
bash teardown.sh
```

It asks you to type the stack name (`holiday-helper` by default), deletes the stack, retries once
if needed, and checks for leftovers.

## Rules

- Only delete a stack whose description starts with `AWS Holiday Helper workshop`. Check it in the
  stack's **Stack info** tab first.
- Work in the account and region the stack is in. Check with `aws sts get-caller-identity` and
  `aws configure get region`.
- Only delete resources the stack created. They carry the tag
  `aws:cloudformation:stack-name` with the stack's name, or appear in the stack's **Resources** tab.
- Use the credentials you already have. Never create access keys or paste credentials into a chat,
  file or command line.
- An agent must show the stack name, account and region and get a clear "yes" before deleting.

## Steps in the console

1. Open **CloudFormation** and select the stack, `holiday-helper` unless you chose another name.
2. Choose **Delete**, then confirm. The status becomes `DELETE_IN_PROGRESS`.
3. Wait and refresh now and then. CloudFront takes the longest, often 10 minutes or more. The stack
   disappears when deletion completes.
4. If the status becomes `DELETE_FAILED`, open **Events**, find the failed resources, use the table
   below, then choose **Retry delete**.
5. Check for leftovers even after a successful delete.

## When the delete fails

| Resource that failed | Usual reason | What to do |
|---|---|---|
| `HelperDistribution` (CloudFront) | The distribution was still disabling or deploying | Wait 15 minutes, then retry |
| `HelperVpcOrigin` | The distribution using it was not gone yet | Retry after the distribution is deleted |
| `Vpc`, `PrivateSubnet`, `HelperSecurityGroup` | A CloudFront VPC-origin network interface is still being removed | Wait 10-20 minutes, then retry |
| `InternetGateway` or `GatewayAttachment` | The NAT gateway address was still attached | Retry after `NatGateway` and `NatAddress` are gone |
| `KnowledgeTable` | The table was still deleting | Wait a minute, then retry |
| `UserPool` | Someone enabled deletion protection | Turn deletion protection off in Cognito, then retry |
| Anything with `AccessDenied` | The signed-in user cannot delete that resource | Sign in as the administrator user from prework and retry |

If a retry fails twice, **Retry delete** can retain a resource and delete the rest. Use that only as
a last step, then delete the retained resource by hand using its physical id from **Resources**.

## Check for leftovers

These parts cost money or hold data if they survive. Each should be gone.

| What | Read-only CLI check |
|---|---|
| Server | `aws ec2 describe-instances --filters Name=tag:aws:cloudformation:stack-name,Values=holiday-helper Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId'` |
| NAT gateway | `aws ec2 describe-nat-gateways --filter Name=tag:aws:cloudformation:stack-name,Values=holiday-helper Name=state,Values=pending,available,failed --query 'NatGateways[].NatGatewayId'` |
| Elastic IP | `aws ec2 describe-addresses --filters Name=tag:aws:cloudformation:stack-name,Values=holiday-helper --query 'Addresses[].AllocationId'` |
| HTTPS link | `aws cloudfront list-distributions --query "DistributionList.Items[?Comment=='AWS Holiday Helper (holiday-helper)'].Id"` |
| Knowledge table | `aws dynamodb list-tables --query "TableNames[?@=='holiday-helper-knowledge']"` |
| Sign-in | `aws cognito-idp list-user-pools --max-results 60 --query "UserPools[?Name=='holiday-helper-users'].Id"` |

Replace `holiday-helper` with your stack name if you chose another. Empty output (`[]`) means the
resource is gone. `bash teardown.sh --check` runs these checks without deleting.

## Maintainers only: the image publishing stack

The `infra/publish-image.yaml` stack holds the public image attendees download. Delete it only when
no workshop needs the image, because attendee stacks cannot start without it.

1. Delete the images first. CloudFormation cannot delete an ECR Public repository that still has
   images: open **Amazon ECR > Public repositories > holiday-helper**, select all images and delete
   them.
2. Delete the publishing stack in CloudFormation in `us-east-1`.
3. Remove the `HOLIDAY_HELPER_PUBLISH_ROLE_ARN` variable from the GitHub repository's Actions settings.