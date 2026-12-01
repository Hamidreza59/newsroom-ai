import * as cdk from "aws-cdk-lib";
import { NewsroomLaunchStack } from "../lib/newsroom-launch-stack";

const app = new cdk.App();
const ctx = (key: string) => app.node.tryGetContext(key);

const budgetEmail = ctx("budgetEmail");
if (!budgetEmail) {
  throw new Error("Set the budget alert address: cdk <cmd> -c budgetEmail=you@example.com");
}

new NewsroomLaunchStack(app, "NewsroomLaunchStack", {
  env: { region: ctx("region") ?? "us-east-1" },
  instanceType: ctx("instanceType") ?? "t4g.micro",
  budgetEmail,
  monthlyBudgetUsd: Number(ctx("monthlyBudgetUsd") ?? 20),
  githubRepo: ctx("githubRepo") ?? "Hamidreza59/newsroom-ai",
  githubBranch: ctx("githubBranch") ?? "main",
  domain: ctx("domain") ?? "aeqora.ai",
  createOidcProvider: String(ctx("createOidcProvider") ?? "true") !== "false",
});
