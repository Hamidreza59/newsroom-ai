import * as cdk from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { describe, expect, it } from "vitest";
import { NewsroomLaunchStack } from "../lib/newsroom-launch-stack";
import { NewsroomPipelineStack, NewsroomPipelineStackProps } from "../lib/newsroom-pipeline-stack";

type Overrides = Partial<Omit<NewsroomPipelineStackProps, "vpc" | "bucket" | "repos">>;

function build(overrides: Overrides = {}) {
  const app = new cdk.App();
  const env = { region: "us-east-1", account: "123456789012" };
  const launch = new NewsroomLaunchStack(app, "Launch", {
    env,
    instanceType: "t4g.micro",
    budgetEmail: "test@example.com",
    monthlyBudgetUsd: 25,
    githubRepo: "o/r",
    githubSubPrefix: "repo:o/r",
    githubBranch: "main",
    domain: "example.com",
    createOidcProvider: true,
  });
  const stack = new NewsroomPipelineStack(app, "Pipeline", {
    env,
    vpc: launch.vpc,
    bucket: launch.bucket,
    repos: launch.pipelineRepos,
    imageTag: "latest",
    bedrockModel: "",
    bedrockFastModel: "",
    ttsProvider: "polly",
    youtubePrivacy: "private",
    pipelineMode: "live",
    scheduleEnabled: false,
    notifyEmail: "hello@aeqora.ai",
    ...overrides,
  });
  return Template.fromStack(stack);
}

type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

const SIZES: Record<string, [string, string]> = {
  agents: ["1024", "2048"],
  voice: ["1024", "2048"],
  studio: ["4096", "8192"],
  publisher: ["512", "1024"],
  youtube: ["512", "1024"],
};

function tasksByService(template: Template) {
  const defs = template.findResources("AWS::ECS::TaskDefinition");
  return Object.fromEntries(
    Object.entries(defs).map(([logicalId, def]) => [def.Properties.ContainerDefinitions[0].Name as string, { logicalId, def: def as Json }]),
  );
}

function roleStatements(template: Template, taskLogicalId: string, kind: "TaskRoleArn" | "ExecutionRoleArn"): Json[] {
  const def = template.findResources("AWS::ECS::TaskDefinition")[taskLogicalId];
  const roleId = def.Properties[kind]["Fn::GetAtt"][0];
  return Object.values(template.findResources("AWS::IAM::Policy"))
    .filter((p) => JSON.stringify(p.Properties.Roles).includes(roleId))
    .flatMap((p) => p.Properties.PolicyDocument.Statement as Json[]);
}

const actionsOf = (s: Json) => [s.Action].flat() as string[];

function stateMachine(template: Template): Json {
  const [machine] = Object.values(template.findResources("AWS::StepFunctions::StateMachine"));
  const parts = machine.Properties.DefinitionString["Fn::Join"][1] as unknown[];
  return JSON.parse(parts.map((p) => (typeof p === "string" ? p : "X")).join(""));
}

describe("NewsroomPipelineStack", () => {
  const template = build();
  const tasks = tasksByService(template);

  it("creates one right-sized ARM64 Fargate task per service", () => {
    expect(Object.keys(tasks).sort()).toEqual(Object.keys(SIZES).sort());
    for (const [name, [cpu, memory]] of Object.entries(SIZES)) {
      const props = tasks[name].def.Properties;
      expect(props.Cpu).toBe(cpu);
      expect(props.Memory).toBe(memory);
      expect(props.RequiresCompatibilities).toEqual(["FARGATE"]);
      expect(props.RuntimePlatform).toEqual({ CpuArchitecture: "ARM64", OperatingSystemFamily: "LINUX" });
    }
    expect(tasks.studio.def.Properties.EphemeralStorage).toEqual({ SizeInGiB: 30 });
    expect(tasks.agents.def.Properties.EphemeralStorage).toBeUndefined();
  });

  it("keeps logs for 14 days and enables both Fargate capacity providers", () => {
    const groups = Object.values(template.findResources("AWS::Logs::LogGroup"));
    expect(groups).toHaveLength(5);
    for (const g of groups) expect(g.Properties.RetentionInDays).toBe(14);
    template.hasResourceProperties("AWS::ECS::ClusterCapacityProviderAssociations", {
      CapacityProviders: ["FARGATE", "FARGATE_SPOT"],
    });
  });

  it("only the youtube task gets the three SSM secrets", () => {
    for (const [name, { def }] of Object.entries(tasks)) {
      const secrets = (def.Properties.ContainerDefinitions[0].Secrets ?? []) as Json[];
      if (name !== "youtube") {
        expect(secrets).toEqual([]);
        continue;
      }
      const byName = Object.fromEntries(secrets.map((s) => [s.Name, JSON.stringify(s.ValueFrom)]));
      expect(Object.keys(byName).sort()).toEqual(["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"]);
      expect(byName.YOUTUBE_CLIENT_ID).toContain("parameter/newsroom/youtube/client_id");
      expect(byName.YOUTUBE_CLIENT_SECRET).toContain("parameter/newsroom/youtube/client_secret");
      expect(byName.YOUTUBE_REFRESH_TOKEN).toContain("parameter/newsroom/youtube/refresh_token");
    }
    template.resourceCountIs("AWS::SSM::Parameter", 0);
  });

  it("no other role can read SSM parameters", () => {
    for (const [name, { logicalId }] of Object.entries(tasks)) {
      for (const kind of ["TaskRoleArn", "ExecutionRoleArn"] as const) {
        const reads = roleStatements(template, logicalId, kind).some((s) =>
          actionsOf(s).some((a) => a.startsWith("ssm:")),
        );
        expect(reads, `${name} ${kind}`).toBe(name === "youtube" && kind === "ExecutionRoleArn");
      }
    }
  });

  it("only the agents role can call Bedrock, only voice can call Polly", () => {
    for (const [name, { logicalId }] of Object.entries(tasks)) {
      const all = roleStatements(template, logicalId, "TaskRoleArn").flatMap(actionsOf);
      expect(all.some((a) => a.startsWith("bedrock:")), name).toBe(name === "agents");
      expect(all.includes("polly:SynthesizeSpeech"), name).toBe(name === "voice");
    }
    const bedrock = roleStatements(template, tasks.agents.logicalId, "TaskRoleArn").find((s) =>
      actionsOf(s).includes("bedrock:InvokeModel"),
    );
    const resources = JSON.stringify(bedrock?.Resource);
    for (const region of ["us-east-1", "us-east-2", "us-west-2"]) {
      expect(resources).toContain(`:bedrock:${region}::foundation-model/*`);
    }
    expect(resources).toContain("inference-profile/*");
    expect(resources).toContain("::foundation-model/*");
  });

  it("scopes S3 per service with no s3:* and no wildcard resource", () => {
    const prefixes: Record<string, string[]> = {
      agents: ["episodes/*", "state/*"],
      voice: ["episodes/*"],
      studio: ["episodes/*"],
      publisher: ["episodes/*", "out/*"],
      youtube: ["episodes/*"],
    };
    for (const [name, { logicalId }] of Object.entries(tasks)) {
      const s3 = roleStatements(template, logicalId, "TaskRoleArn").filter((s) =>
        actionsOf(s).some((a) => a.startsWith("s3:")),
      );
      for (const s of s3) {
        for (const a of actionsOf(s)) expect(a).not.toMatch(/^s3:\*$|^\*$/);
        expect(s.Resource).not.toBe("*");
      }
      const objects = s3.find((s) => actionsOf(s).includes("s3:PutObject"))!;
      const resource = JSON.stringify(objects.Resource);
      for (const p of prefixes[name]) expect(resource).toContain(p);
      expect(resource.match(/\/\*/g)).toHaveLength(prefixes[name].length);
      const list = s3.find((s) => actionsOf(s).includes("s3:ListBucket"))!;
      expect(list.Condition).toEqual({ StringLike: { "s3:prefix": prefixes[name] } });
    }
  });

  it("youtube may additionally PutObject only out/*/youtube_embed.json", () => {
    const puts = roleStatements(template, tasks.youtube.logicalId, "TaskRoleArn").filter(
      (s) => actionsOf(s).length === 1 && actionsOf(s)[0] === "s3:PutObject",
    );
    expect(puts).toHaveLength(1);
    const resource = JSON.stringify(puts[0].Resource);
    expect(resource).toContain("out/*/youtube_embed.json");
    expect(resource.match(/\/\*/g)).toHaveLength(1);
  });

  it("only the agents step runs --fresh, and only the agents role can delete (episodes/* only)", () => {
    for (const [name, { def, logicalId }] of Object.entries(tasks)) {
      const command = def.Properties.ContainerDefinitions[0].Command as string[];
      expect(command.includes("--fresh"), name).toBe(name === "agents");
      const deletes = roleStatements(template, logicalId, "TaskRoleArn").filter((s) =>
        actionsOf(s).some((a) => a === "s3:DeleteObject" || a === "s3:*"),
      );
      if (name !== "agents") {
        expect(deletes, name).toEqual([]);
        continue;
      }
      expect(deletes).toHaveLength(1);
      expect(actionsOf(deletes[0])).toEqual(["s3:DeleteObject"]);
      const resource = JSON.stringify(deletes[0].Resource);
      expect(resource).toContain("episodes/*");
      expect(resource.match(/\/\*/g)).toHaveLength(1);
    }
  });

  it("passes the execution name to the youtube task as PIPELINE_RUN_ID, and only there", () => {
    const states = stateMachine(template).States as Json;
    for (const name of ["agents", "voice", "studio", "publisher", "youtube"]) {
      for (const prefix of ["RunSpot", "RunOnDemand"]) {
        const env = states[`${prefix}-${name}`].Parameters.Overrides.ContainerOverrides[0].Environment as Json[];
        const runId = env.find((e) => e.Name === "PIPELINE_RUN_ID");
        if (name === "youtube") expect(runId).toEqual({ Name: "PIPELINE_RUN_ID", "Value.$": "$$.Execution.Name" });
        else expect(runId).toBeUndefined();
      }
    }
  });

  it("task security group has no inbound rules", () => {
    for (const group of Object.values(template.findResources("AWS::EC2::SecurityGroup"))) {
      expect(group.Properties.SecurityGroupIngress ?? []).toEqual([]);
    }
  });

  it("wires the agents and mock/demo settings through commands and env", () => {
    const env = (name: string) => tasks[name].def.Properties.ContainerDefinitions[0].Environment as Json[];
    expect(env("agents")).toEqual(expect.arrayContaining([{ Name: "LLM_PROVIDER", Value: "bedrock" }]));
    expect(env("agents")).toEqual(expect.arrayContaining([{ Name: "LLM_CALL_BUDGET", Value: "25" }]));
    expect(env("voice")).toEqual(expect.arrayContaining([{ Name: "TTS_PROVIDER", Value: "polly" }]));
    expect(env("youtube")).toEqual(expect.arrayContaining([{ Name: "YOUTUBE_PRIVACY", Value: "private" }]));
    expect(env("studio").map((e) => e.Name)).not.toContain("LLM_PROVIDER");
  });

  it("is a Standard state machine with a 2h timeout", () => {
    template.hasResourceProperties("AWS::StepFunctions::StateMachine", {
      StateMachineName: "newsroom-daily",
      StateMachineType: "STANDARD",
    });
    expect(stateMachine(template).TimeoutSeconds).toBe(7200);
  });

  it("runs five steps in order, each Spot first then on-demand, then notifies", () => {
    const states = stateMachine(template).States as Json;
    const order = ["agents", "voice", "studio", "publisher", "youtube"];
    order.forEach((name, i) => {
      const spot = states[`RunSpot-${name}`];
      const onDemand = states[`RunOnDemand-${name}`];
      expect(spot.Parameters.CapacityProviderStrategy).toEqual([{ CapacityProvider: "FARGATE_SPOT", Weight: 1 }]);
      expect(onDemand.Parameters.CapacityProviderStrategy).toEqual([{ CapacityProvider: "FARGATE", Weight: 1 }]);
      expect(spot.Catch[0].Next).toBe(`RunOnDemand-${name}`);
      expect(onDemand.Catch[0].Next).toBe(`FailedAt-${name}`);
      const following = i + 1 < order.length ? `RunSpot-${order[i + 1]}` : "ReadRunSummary";
      expect(spot.Next).toBe(following);
      expect(onDemand.Next).toBe(following);
      expect(spot.Resource).toContain("ecs:runTask.sync");
    });
    expect(states.FailedAtVoice ?? states["FailedAt-voice"].Next).toBe("NotifyFailure");
    expect(states.HasDate.Default).toBe("SetDate");
  });

  it("reads the run summary from S3 and still notifies when it is missing", () => {
    const states = stateMachine(template).States as Json;
    const read = states.ReadRunSummary;
    expect(read.Resource).toContain("aws-sdk:s3:getObject");
    expect(JSON.stringify(read.Parameters)).toContain("episodes/{}/run_summary.txt");
    expect(read.Next).toBe("NotifySuccess");
    expect(read.Catch[0].Next).toBe("NoRunSummary");
    expect(states.NoRunSummary.Next).toBe("NotifySuccess");
    expect(JSON.stringify(states.NotifySuccess.Parameters)).toContain("$.summary.Body");
    const grants = JSON.stringify(template.findResources("AWS::IAM::Policy"));
    expect(grants).toContain("s3:GetObject");
  });

  it("skips the youtube step in demo mode", () => {
    const demo = build({ pipelineMode: "demo" });
    const states = stateMachine(demo).States as Json;
    expect(states["RunSpot-youtube"]).toBeUndefined();
    expect(states["RunSpot-publisher"].Next).toBe("ReadRunSummary");
    const agents = tasksByService(demo).agents.def.Properties.ContainerDefinitions[0].Command as string[];
    expect(agents).toEqual(expect.arrayContaining(["--llm", "mock", "--offline"]));
    expect(Object.keys(tasksByService(demo))).not.toContain("youtube");
  });

  it("demo mode publishes to demo/ and cannot write the live out/ prefix", () => {
    const demo = build({ pipelineMode: "demo" });
    const t = tasksByService(demo).publisher;
    const command = t.def.Properties.ContainerDefinitions[0].Command as string[];
    expect(command[command.indexOf("--site-prefix") + 1]).toBe("demo");
    const objects = roleStatements(demo, t.logicalId, "TaskRoleArn").find((s) => actionsOf(s).includes("s3:PutObject"))!;
    const resource = JSON.stringify(objects.Resource);
    expect(resource).toContain("demo/*");
    expect(resource).not.toContain("out/*");
    const live = tasksByService(template).publisher.def.Properties.ContainerDefinitions[0].Command as string[];
    expect(live[live.indexOf("--site-prefix") + 1]).toBe("out");
  });

  it("does not grant the nonexistent bedrock:Converse actions", () => {
    expect(JSON.stringify(template.toJSON())).not.toContain("bedrock:Converse");
  });

  it("publishes to the newsroom-pipeline topic with an email subscription", () => {
    template.hasResourceProperties("AWS::SNS::Topic", { TopicName: "newsroom-pipeline" });
    template.hasResourceProperties("AWS::SNS::Subscription", { Protocol: "email", Endpoint: "hello@aeqora.ai" });
  });

  it("creates the weekday 17:30 New York schedule disabled by default", () => {
    template.hasResourceProperties("AWS::Scheduler::Schedule", {
      ScheduleExpression: "cron(30 17 ? * MON-FRI *)",
      ScheduleExpressionTimezone: "America/New_York",
      FlexibleTimeWindow: { Mode: "OFF" },
      State: "DISABLED",
      Target: Match.objectLike({ Input: "{}" }),
    });
  });

  it("enables the schedule only when asked", () => {
    build({ scheduleEnabled: true }).hasResourceProperties("AWS::Scheduler::Schedule", { State: "ENABLED" });
  });
});
