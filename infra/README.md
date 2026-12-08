# newsroom-infra

AWS CDK (TypeScript) stack for the cheap launch: one Graviton EC2 instance running Docker Compose behind a Cloudflare Tunnel, with a private S3 bucket for published content and ECR for images. Tests and `synth` never touch AWS.

```
Browser -> Cloudflare (DNS, TLS, CDN) -> Cloudflare Tunnel -> EC2 (web, api, mcp, cloudflared)
                                                                 ^ S3 sync every 10 min   ^ images from ECR
```

## What it creates (`NewsroomLaunchStack`)

| Resource | Notes |
|---|---|
| VPC | 1 AZ, one public subnet, no NAT gateway, no VPC endpoints, default security group locked down |
| EC2 instance | Amazon Linux 2023 arm64, `t4g.micro` by default, 20 GB encrypted gp3, IMDSv2 required, public IPv4, **no inbound rules** (admin through SSM) |
| User data | Docker + compose plugin, 2 GB swap, `/srv/newsroom/{out,data}`, `newsroom-sync.timer` (S3 to disk every 10 min), `newsroom-compose.service` |
| ECR | `newsroom/web`, `newsroom/api`, `newsroom/mcp`; scan on push, keep last 10 images, retained on delete |
| S3 content bucket | Private, SSE-S3, versioned, noncurrent versions expire after 30 days, TLS only, retained on delete |
| AWS Budgets | Monthly cost budget, email at 80% actual and 100% forecasted |
| GitHub OIDC | Provider (optional) and a deploy role that only `<githubSubPrefix>:ref:refs/heads/<githubBranch>` can assume |

The deploy role can push to the three ECR repos, write `deploy/*` in the bucket, and run `AWS-RunShellScript` on this one instance.

## Cost estimate (approximate, verify in the AWS pricing calculator)

| Item | Monthly |
|---|---|
| `t4g.micro` on-demand | ~$6 |
| 20 GB gp3 | ~$1.6 |
| Public IPv4 address | ~$3.6 |
| S3 + ECR + data transfer | < $1 |
| Cloudflare (free plan, Tunnel) | $0 |
| **Total** | **~$11-12** |

The budget defaults to $20/month.

## Configuration

Pass with `-c key=value` (or set in `cdk.json` context).

| Context | Default | Meaning |
|---|---|---|
| `budgetEmail` | none, required | Budget alert address. For `synth` any placeholder works; `npm run synth` uses `$BUDGET_EMAIL` or `you@example.com` |
| `instanceType` | `t4g.micro` | Must be Graviton (arm64) |
| `monthlyBudgetUsd` | `20` | Monthly cost budget in USD |
| `githubRepo` | `Hamidreza59/newsroom-ai` | Repo allowed to assume the deploy role |
| `githubSubPrefix` | `repo:Hamidreza59@8699424/newsroom-ai@1470544678` | OIDC `sub` prefix; `gh api repos/<owner>/<repo>/actions/oidc/customization/sub` shows it |
| `githubBranch` | `main` | Branch allowed to assume the deploy role |
| `domain` | `aeqora.ai` | Emitted as an output (the Cloudflare side is managed by hand) |
| `region` | `us-east-1` | Deployment region |
| `createOidcProvider` | `true` | Set `false` if the account already has the GitHub OIDC provider |

The stack is account-agnostic: it deploys to whichever account your credentials belong to, so synth needs no lookups or credentials.

## Prerequisites

1. AWS account with MFA enabled on the root user; do not use root for anything else.
2. An IAM Identity Center user with admin on the account, then `aws configure sso --profile newsroom` and `aws sso login --profile newsroom`.
3. Node 22, and `npm install` at the repo root.
4. Bootstrap CDK once per account and region: `cd infra && npx cdk bootstrap aws://<account-id>/us-east-1 --profile newsroom`.

## Deploy

```bash
npm install
make infra-test
make infra-synth
export AWS_PROFILE=newsroom
make infra-deploy BUDGET_EMAIL=you@example.com
# GitHub OIDC provider already exists in the account:
# cd infra && npx cdk deploy -c budgetEmail=you@example.com -c createOidcProvider=false
```

Budget alerts go straight to the configured email address (no subscription confirmation needed). The stack outputs the instance id, bucket name, ECR repository URIs and deploy role ARN.

### Create the SSM env parameter

The instance reads `/newsroom/env` (a SecureString, default KMS key) on every start. Each line is `KEY=value`:

```bash
aws ssm put-parameter --profile newsroom --region us-east-1 \
  --name /newsroom/env --type SecureString --overwrite \
  --value "$(printf 'CLOUDFLARE_TUNNEL_TOKEN=%s\n' '<token from Cloudflare>')"
```

Add any other runtime variables on further lines. It is the only secret in the setup; nothing is committed.

### GitHub repository variables

Set under Settings, Secrets and variables, Actions, **Variables**. The workflow skips itself while `AWS_DEPLOY_ROLE_ARN` is empty.

| Variable | Value |
|---|---|
| `AWS_DEPLOY_ROLE_ARN` | `DeployRoleArn` output |
| `AWS_REGION` | `us-east-1` |
| `CONTENT_BUCKET` | `ContentBucketName` output |
| `INSTANCE_ID` | `InstanceId` output |
| `PUBLIC_API_URL` | `https://api.aeqora.ai` (baked into the web build) |

Then run the `deploy` workflow (Actions, deploy, Run workflow) or push to `main`. It builds arm64 images, uploads `deploy/compose.prod.yml` and restarts the stack over SSM. The instance retries `newsroom-compose` every minute until the parameter, compose file and images exist, so first boot self-heals.

### Publish content

The daily pipeline runs on your computer and uploads the result:

```bash
make episode
make publish-remote DATE=2026-12-01 BUCKET=<bucket> AWS_PROFILE=newsroom
```

Videos (`*.mp4`) and audio stay local (videos go to YouTube); thumbnails and JSON are uploaded and appear on the site within 10 minutes.

## Shell access (no SSH)

```bash
aws ssm start-session --profile newsroom --region us-east-1 --target <InstanceId>
sudo systemctl status newsroom-compose newsroom-sync.timer
sudo docker compose -p newsroom -f /srv/newsroom/compose.prod.yml ps
```

Requires the Session Manager plugin for the AWS CLI.

## Notes

- Changing the user data, AMI or instance type replaces the instance. Content is in S3, but the `mcp-data` volume (RAG archive, coverage memory) is lost on replacement.
- The AMI is resolved from the public SSM parameter at deploy time, so a later `cdk deploy` may roll to a newer AMI.

## Teardown

`npx cdk destroy` removes the VPC, instance, roles, budget and OIDC provider. These are **retained** and must be deleted by hand if you want them gone: the S3 content bucket (empty it, including versions), the three ECR repositories, and the `/newsroom/env` SSM parameter (not managed by CDK). If the OIDC provider is shared with other stacks, deploy with `createOidcProvider=false` so destroy leaves it alone.

## Development

```bash
npm run test -w newsroom-infra       # vitest assertions on the synthesized template
npm run synth -w newsroom-infra      # cdk synth, no AWS credentials needed
npm run typecheck -w newsroom-infra
```
