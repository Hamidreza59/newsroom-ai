import * as cdk from "aws-cdk-lib";
import { contextFlag } from "../lib/context";
import { NewsroomLaunchStack } from "../lib/newsroom-launch-stack";
import { NewsroomPipelineStack } from "../lib/newsroom-pipeline-stack";

const app = new cdk.App();
const ctx = (key: string) => app.node.tryGetContext(key);

const budgetEmail = ctx("budgetEmail");
if (!budgetEmail) {
  throw new Error("Set the budget alert address: cdk <cmd> -c budgetEmail=you@example.com");
}

const launch = new NewsroomLaunchStack(app, "NewsroomLaunchStack", {
  env: { region: ctx("region") ?? "us-east-1" },
  instanceType: ctx("instanceType") ?? "t4g.micro",
  budgetEmail,
  monthlyBudgetUsd: Number(ctx("monthlyBudgetUsd") ?? 25),
  githubRepo: ctx("githubRepo") ?? "Hamidreza59/newsroom-ai",
  githubSubPrefix: ctx("githubSubPrefix") ?? "repo:Hamidreza59@8699424/newsroom-ai@1470544678",
  githubBranch: ctx("githubBranch") ?? "main",
  domain: ctx("domain") ?? "aeqora.ai",
  amiId: ctx("amiId") || undefined,
  createOidcProvider: String(ctx("createOidcProvider") ?? "true") !== "false",
});

const bedrockModel = ctx("bedrockModel") ?? "";
const pipelineMode = ctx("pipelineMode") ?? (bedrockModel ? "live" : "demo");
if (pipelineMode !== "demo" && pipelineMode !== "live") {
  throw new Error("pipelineMode must be demo or live");
}
if (pipelineMode === "live" && !bedrockModel) {
  throw new Error("pipelineMode=live needs -c bedrockModel=<model or inference profile id>");
}

new NewsroomPipelineStack(app, "NewsroomPipelineStack", {
  env: { region: ctx("region") ?? "us-east-1" },
  vpc: launch.vpc,
  bucket: launch.bucket,
  repos: launch.pipelineRepos,
  imageTag: ctx("pipelineImageTag") ?? "latest",
  bedrockModel,
  bedrockFastModel: ctx("bedrockFastModel") ?? bedrockModel,
  ttsProvider: ctx("ttsProvider") ?? "polly",
  youtubePrivacy: ctx("youtubePrivacy") ?? "private",
  pipelineMode,
  scheduleEnabled: contextFlag(ctx("scheduleEnabled")),
  notifyEmail: ctx("notifyEmail") ?? "hello@aeqora.ai",
});
