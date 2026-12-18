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
| ECR | `newsroom/web`, `newsroom/api`, `newsroom/mcp` (keep last 10 images) and `newsroom/{agents,voice,studio,publisher,youtube}` (keep last 2); scan on push, retained on delete |
| S3 content bucket | Private, SSE-S3, versioned, noncurrent versions expire after 30 days, objects under `episodes/` expire after 14 days, TLS only, retained on delete |
| AWS Budgets | Monthly cost budget, email at 80% actual and 100% forecasted |
| GitHub OIDC | Provider (optional) and a deploy role that only `<githubSubPrefix>:ref:refs/heads/<githubBranch>` can assume |

The deploy role can push to all ECR repos, write `deploy/*` in the bucket, and run `AWS-RunShellScript` on this one instance.

## Cost estimate (approximate, verify in the AWS pricing calculator)

| Item | Monthly |
|---|---|
| `t4g.micro` on-demand | ~$6 |
| 20 GB gp3 | ~$1.6 |
| Public IPv4 address | ~$3.6 |
| S3 + ECR + data transfer | < $1 |
| Cloudflare (free plan, Tunnel) | $0 |
| **Total** | **~$11-12** |

The budget defaults to $25/month (alerts at 80% actual, i.e. $20, and 100% forecasted). With the daily pipeline the total stays under $25.

## Configuration

Pass with `-c key=value` (or set in `cdk.json` context).

| Context | Default | Meaning |
|---|---|---|
| `budgetEmail` | none, required | Budget alert address. For `synth` any placeholder works; `npm run synth` uses `$BUDGET_EMAIL` or `you@example.com` |
| `instanceType` | `t4g.micro` | Must be Graviton (arm64) |
| `monthlyBudgetUsd` | `25` | Monthly cost budget in USD |
| `githubRepo` | `Hamidreza59/newsroom-ai` | Repo allowed to assume the deploy role |
| `githubSubPrefix` | `repo:Hamidreza59@8699424/newsroom-ai@1470544678` | OIDC `sub` prefix; `gh api repos/<owner>/<repo>/actions/oidc/customization/sub` shows it |
| `githubBranch` | `main` | Branch allowed to assume the deploy role |
| `domain` | `aeqora.ai` | Emitted as an output (the Cloudflare side is managed by hand) |
| `region` | `us-east-1` | Deployment region |
| `createOidcProvider` | `true` | Set `false` if the account already has the GitHub OIDC provider |

The stack is account-agnostic: it deploys to whichever account your credentials belong to, so synth needs no lookups or credentials.

## Daily pipeline (`NewsroomPipelineStack`)

One container image and one Fargate task per service (`agents`, `voice`, `studio`, `publisher`, `youtube`), orchestrated by a Step Functions Standard state machine `newsroom-daily`. Steps hand files to each other through `s3://<bucket>/episodes/<date>/`; the publisher also publishes to `out/` (what the site instance syncs every 10 minutes) and the agents keep `state/newsroom.db`. The wrapper that does the S3 pull/push around each command is `newsroom-step` (Python services) or `services/studio/scripts/s3-step.mjs` (studio); it uploads results even when the command fails. `SKIP_S3=true` skips S3 for local runs.

| Resource | Notes |
|---|---|
| ECS cluster | Fargate and Fargate Spot capacity providers, no container insights |
| Task definitions (ARM64) | agents 1 vCPU / 2 GB, voice 1 / 2, studio 4 / 8 with 30 GB ephemeral, publisher 0.5 / 1, youtube 0.5 / 1; one 14-day log group each |
| Task roles | S3 on `episodes/*` for all; agents also `state/*` and Bedrock invoke (foundation models in us-east-1, us-east-2, us-west-2 and inference profiles); voice also `polly:SynthesizeSpeech`; publisher also `out/*`. Only the youtube task gets the three SSM secrets |
| State machine | `newsroom-daily`, 2 h timeout. Each step runs on Fargate Spot and retries once on on-demand Fargate; then the next step. A failure after the retry publishes to SNS and fails |
| SNS | Topic `newsroom-pipeline`, email subscription to `notifyEmail`. Unlike Budgets, **SNS email subscriptions need the confirmation click** in the first email |
| EventBridge Scheduler | `cron(30 17 ? * MON-FRI *)` in `America/New_York`, **disabled by default** |

The YouTube credentials are SecureString parameters created by hand (see `services/youtube/README.md`): `/newsroom/youtube/client_id`, `/newsroom/youtube/client_secret`, `/newsroom/youtube/refresh_token`. CDK only references them.

### Context values

| Context | Default | Meaning |
|---|---|---|
| `bedrockModel` | cdk.json (`us.anthropic.claude-haiku-4-5-20251001-v1:0`) | Bedrock model or inference profile id for the agents (`BEDROCK_MODEL`); required for live runs |
| `bedrockFastModel` | cdk.json (`qwen.qwen3-vl-235b-a22b`) | Cheaper model for fast steps (`BEDROCK_FAST_MODEL`) |
| `ttsProvider` | `polly` | `TTS_PROVIDER` for the voice task |
| `youtubePrivacy` | `private` | `private`, `unlisted` or `public` |
| `pipelineMode` | `live` (cdk.json) | `live` is the real chain (Bedrock, Polly, YouTube upload) and is the default; `demo` runs offline mock providers with silent audio and no YouTube step (the mock episode is published only under `demo/` in the bucket, never the live `out/` prefix, and the demo publisher role cannot write `out/`); select it with `-c pipelineMode=demo`. `live` without `bedrockModel` fails at synth |
| `pipelineImageTag` | `latest` | Image tag the tasks run |
| `scheduleEnabled` | `false` | `true` enables the weekday schedule |
| `notifyEmail` | `hello@aeqora.ai` | SNS subscriber |

### Deploy (CloudShell)

Zip and upload the repo (without `node_modules`) to CloudShell, then:

```bash
cd infra && npm install
npx cdk deploy --all -c budgetEmail=hello@aeqora.ai
```

This deploys live mode by default (models and `pipelineMode` come from cdk.json) with the schedule disabled. For an offline demo run add `-c pipelineMode=demo`.

Push to `main` first so GitHub Actions builds the five service images, and confirm the SNS email subscription.

### Run it

- Manually: Step Functions console, `newsroom-daily`, Start execution with `{}`. The date defaults to the UTC date of the execution start, which matches New York for the 17:30 ET schedule; for a manual run after 7 pm ET (or a re-run) pass `{"date": "YYYY-MM-DD"}`.
- Schedule: redeploy with `-c scheduleEnabled=true`. Once enabled, also put `"scheduleEnabled": true` in cdk.json so later deploys don't turn it off.
- Public videos: redeploy with `-c youtubePrivacy=public`. The uploader still forces private when guardrails ask for review.

### Cost (approximate, per month, ~22 runs)

| Step (typical run) | On Spot | On-demand |
|---|---|---|
| agents, ~15 min, 1 vCPU / 2 GB | $0.003 | $0.010 |
| voice, ~10 min, 1 vCPU / 2 GB | $0.002 | $0.007 |
| studio, ~30 min, 4 vCPU / 8 GB | $0.024 | $0.079 |
| publisher + youtube, ~5 min total, 0.5 vCPU / 1 GB | $0.001 | $0.002 |
| **Per run** | **~$0.03** | **~$0.10** |

Fargate is ~$0.7 (Spot) to ~$2.2 (on-demand) a month. Bedrock is model-dependent (roughly $1-3), Polly about $3-4 with the default generative engine (about half with `POLLY_ENGINE=neural`), ECR and logs under $0.5. The agents task sets `LLM_CALL_BUDGET=25` to cap LLM calls per run. Pipeline total about **$3-8/month** on top of the ~$12 site, so under $25 with the budget alert at $20.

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
- The AMI is pinned via the `amiId` context in `cdk.json`, so `cdk deploy` never rolls the instance to a newer AMI. To patch the OS deliberately, update `amiId`: this REPLACES the instance (new instance id, update the GitHub `INSTANCE_ID` variable, `mcp-data` volume is lost). Unset `amiId` to fall back to the latest Amazon Linux 2023 AMI resolved at deploy time.

## Teardown

`npx cdk destroy` removes the VPC, instance, roles, budget and OIDC provider. These are **retained** and must be deleted by hand if you want them gone: the S3 content bucket (empty it, including versions), the three ECR repositories, and the `/newsroom/env` SSM parameter (not managed by CDK). If the OIDC provider is shared with other stacks, deploy with `createOidcProvider=false` so destroy leaves it alone.

## Development

```bash
npm run test -w newsroom-infra       # vitest assertions on the synthesized template
npm run synth -w newsroom-infra      # cdk synth, no AWS credentials needed
npm run typecheck -w newsroom-infra
```
