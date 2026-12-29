import * as cdk from "aws-cdk-lib";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecs from "aws-cdk-lib/aws-ecs";
import * as iam from "aws-cdk-lib/aws-iam";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as scheduler from "aws-cdk-lib/aws-scheduler";
import * as sns from "aws-cdk-lib/aws-sns";
import * as subs from "aws-cdk-lib/aws-sns-subscriptions";
import * as ssm from "aws-cdk-lib/aws-ssm";
import * as sfn from "aws-cdk-lib/aws-stepfunctions";
import * as tasks from "aws-cdk-lib/aws-stepfunctions-tasks";
import { Construct } from "constructs";
import { PipelineService } from "./newsroom-launch-stack";

export interface NewsroomPipelineStackProps extends cdk.StackProps {
  vpc: ec2.IVpc;
  bucket: s3.IBucket;
  repos: Record<PipelineService, ecr.IRepository>;
  imageTag: string;
  bedrockModel: string;
  bedrockFastModel: string;
  ttsProvider: string;
  youtubePrivacy: string;
  pipelineMode: "demo" | "live";
  scheduleEnabled: boolean;
  notifyEmail: string;
}

export const SCHEDULE_CRON = "cron(30 17 ? * MON-FRI *)";
export const SCHEDULE_TIMEZONE = "America/New_York";
export const YOUTUBE_PARAMS = {
  YOUTUBE_CLIENT_ID: "/newsroom/youtube/client_id",
  YOUTUBE_CLIENT_SECRET: "/newsroom/youtube/client_secret",
  YOUTUBE_REFRESH_TOKEN: "/newsroom/youtube/refresh_token",
} as const;

const BEDROCK_REGIONS = ["us-east-1", "us-east-2", "us-west-2"];
const OUT = "/data/out";
const PY_STEP = ["newsroom-step"];

interface StepSpec {
  service: PipelineService;
  cpu: number;
  memoryMiB: number;
  ephemeralGiB?: number;
  entryPoint: string[];
  workingDirectory?: string;
  command: string[];
  s3Prefixes: string[];
  environment?: Record<string, string>;
}

export class NewsroomPipelineStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: NewsroomPipelineStackProps) {
    super(scope, id, props);
    const demo = props.pipelineMode === "demo";

    const cluster = new ecs.Cluster(this, "Cluster", { vpc: props.vpc, enableFargateCapacityProviders: true });
    const securityGroup = new ec2.SecurityGroup(this, "TaskSg", {
      vpc: props.vpc,
      description: "Newsroom pipeline tasks: no inbound, all outbound",
      allowAllOutbound: true,
    });
    const topic = new sns.Topic(this, "Topic", { topicName: "newsroom-pipeline" });
    topic.addSubscription(new subs.EmailSubscription(props.notifyEmail));

    const specs: StepSpec[] = [
      {
        service: "agents",
        cpu: 1024,
        memoryMiB: 2048,
        entryPoint: PY_STEP,
        command: [
          "--fresh", "--state", "--push", "episodes", "--",
          "env", "MCP_URL=", "newsroom-agents", "run",
          ...(demo ? ["--offline", "--llm", "mock", "--no-record"] : []),
          "--date", "{date}",
        ],
        s3Prefixes: ["episodes", "state"],
        environment: {
          LLM_PROVIDER: "bedrock",
          BEDROCK_MODEL: props.bedrockModel,
          BEDROCK_FAST_MODEL: props.bedrockFastModel,
          BEDROCK_REGION: "us-east-1",
          LLM_CALL_BUDGET: "25",
        },
      },
      {
        service: "voice",
        cpu: 1024,
        memoryMiB: 2048,
        entryPoint: PY_STEP,
        command: [
          "--pull", "episodes", "--push", "episodes", "--",
          "newsroom-voice", "build", ...(demo ? ["--tts", "silent"] : []), "--date", "{date}",
        ],
        s3Prefixes: ["episodes"],
        environment: { TTS_PROVIDER: props.ttsProvider },
      },
      {
        service: "studio",
        cpu: 4096,
        memoryMiB: 8192,
        ephemeralGiB: 30,
        entryPoint: ["node", "scripts/s3-step.mjs"],
        workingDirectory: "/app/services/studio",
        command: ["--pull", "episodes", "--push", "episodes", "--", "npm", "run", "--silent", "render", "--", `${OUT}/{date}`],
        s3Prefixes: ["episodes"],
      },
      {
        service: "publisher",
        cpu: 512,
        memoryMiB: 1024,
        entryPoint: PY_STEP,
        command: ["--pull", "episodes", "--pull", "web", "--push", "site", "--site-prefix", demo ? "demo" : "out", "--", "newsroom-publisher", "build", "--date", "{date}"],
        s3Prefixes: ["episodes", demo ? "demo" : "out"],
      },
      ...(demo
        ? []
        : [
            {
              service: "youtube" as const,
              cpu: 512,
              memoryMiB: 1024,
              entryPoint: PY_STEP,
              command: ["--pull", "episodes", "--push", "episodes", "--", "newsroom-youtube", "upload", `${OUT}/{date}`],
              s3Prefixes: ["episodes"],
              environment: { YOUTUBE_PRIVACY: props.youtubePrivacy },
            },
          ]),
    ];

    const notifyFailure = tasks.SnsPublish.jsonata(this, "NotifyFailure", {
      topic,
      subject: "Newsroom pipeline FAILED",
      message: sfn.TaskInput.fromText(
        "{% 'Newsroom pipeline failed for ' & $states.input.date & '.' & " +
          "'\nFailed step: ' & $states.input.failedStep & " +
          "'\nError: ' & $states.input.error.Error & " +
          "'\nCause: ' & $substring($states.input.error.Cause, 0, 1000) & " +
          `'\nExecution: ${this.executionLink("")}' & $states.context.Execution.Id %}`,
      ),
    });
    notifyFailure.next(new sfn.Fail(this, "PipelineFailed", { error: "PipelineFailed" }));

    const notifySuccess = new tasks.SnsPublish(this, "NotifySuccess", {
      topic,
      subject: "Newsroom episode published",
      message: sfn.TaskInput.fromText(
        sfn.JsonPath.format(
          "Newsroom pipeline succeeded for {}.\n{}Execution: {}",
          sfn.JsonPath.stringAt("$.date"),
          sfn.JsonPath.stringAt("$.summary.Body"),
          sfn.JsonPath.format(this.executionLink("{}"), sfn.JsonPath.stringAt("$$.Execution.Id")),
        ),
      ),
      resultPath: sfn.JsonPath.DISCARD,
    });

    const readSummary = new tasks.CallAwsService(this, "ReadRunSummary", {
      service: "s3",
      action: "getObject",
      parameters: {
        Bucket: props.bucket.bucketName,
        Key: sfn.JsonPath.format("episodes/{}/run_summary.txt", sfn.JsonPath.stringAt("$.date")),
      },
      iamResources: [props.bucket.arnForObjects("episodes/*")],
      iamAction: "s3:GetObject",
      resultSelector: { "Body.$": "$.Body" },
      resultPath: "$.summary",
    });
    const noSummary = new sfn.Pass(this, "NoRunSummary", {
      result: sfn.Result.fromObject({ Body: "" }),
      resultPath: "$.summary",
    });
    readSummary.addCatch(noSummary, { errors: ["States.ALL"], resultPath: sfn.JsonPath.DISCARD });
    readSummary.next(notifySuccess);
    noSummary.next(notifySuccess);

    let next: sfn.IChainable = readSummary;
    for (const spec of [...specs].reverse()) {
      const { spot, onDemand } = this.buildStep(spec, props, cluster, securityGroup);
      const failedAt = new sfn.Pass(this, `FailedAt-${spec.service}`, {
        result: sfn.Result.fromString(spec.service),
        resultPath: "$.failedStep",
      }).next(notifyFailure);
      spot.addCatch(onDemand, { errors: ["States.ALL"], resultPath: "$.spotError" });
      onDemand.addCatch(failedAt, { errors: ["States.ALL"], resultPath: "$.error" });
      spot.next(next);
      onDemand.next(next);
      next = spot;
    }

    const setDate = new sfn.Pass(this, "SetDate", {
      parameters: {
        date: sfn.JsonPath.arrayGetItem(
          sfn.JsonPath.stringSplit(sfn.JsonPath.stringAt("$$.Execution.StartTime"), "T"),
          0,
        ),
      },
    }).next(next);
    const start = new sfn.Choice(this, "HasDate").when(sfn.Condition.isPresent("$.date"), next).otherwise(setDate);

    const stateMachine = new sfn.StateMachine(this, "StateMachine", {
      stateMachineName: "newsroom-daily",
      stateMachineType: sfn.StateMachineType.STANDARD,
      definitionBody: sfn.DefinitionBody.fromChainable(start),
      timeout: cdk.Duration.hours(2),
    });

    const schedulerRole = new iam.Role(this, "SchedulerRole", {
      assumedBy: new iam.ServicePrincipal("scheduler.amazonaws.com"),
    });
    stateMachine.grantStartExecution(schedulerRole);

    new scheduler.CfnSchedule(this, "DailySchedule", {
      name: "newsroom-daily",
      state: props.scheduleEnabled ? "ENABLED" : "DISABLED",
      scheduleExpression: SCHEDULE_CRON,
      scheduleExpressionTimezone: SCHEDULE_TIMEZONE,
      flexibleTimeWindow: { mode: "OFF" },
      target: { arn: stateMachine.stateMachineArn, roleArn: schedulerRole.roleArn, input: "{}" },
    });

    new cdk.CfnOutput(this, "StateMachineArn", { value: stateMachine.stateMachineArn });
    new cdk.CfnOutput(this, "TopicArn", { value: topic.topicArn });
  }

  private executionLink(id: string): string {
    return `https://${this.region}.console.aws.amazon.com/states/home?region=${this.region}#/v2/executions/details/` + id;
  }

  private buildStep(spec: StepSpec, props: NewsroomPipelineStackProps, cluster: ecs.ICluster, sg: ec2.ISecurityGroup) {
    const name = spec.service;
    const taskDefinition = new ecs.FargateTaskDefinition(this, `Task-${name}`, {
      cpu: spec.cpu,
      memoryLimitMiB: spec.memoryMiB,
      ephemeralStorageGiB: spec.ephemeralGiB,
      runtimePlatform: {
        cpuArchitecture: ecs.CpuArchitecture.ARM64,
        operatingSystemFamily: ecs.OperatingSystemFamily.LINUX,
      },
    });

    const secrets =
      name === "youtube"
        ? Object.fromEntries(
            Object.entries(YOUTUBE_PARAMS).map(([envName, parameterName]) => [
              envName,
              ecs.Secret.fromSsmParameter(
                ssm.StringParameter.fromSecureStringParameterAttributes(this, `Param-${envName}`, { parameterName }),
              ),
            ]),
          )
        : undefined;

    const container = taskDefinition.addContainer(name, {
      image: ecs.ContainerImage.fromEcrRepository(props.repos[name], props.imageTag),
      logging: ecs.LogDrivers.awsLogs({
        streamPrefix: name,
        logGroup: new logs.LogGroup(this, `Logs-${name}`, {
          retention: logs.RetentionDays.TWO_WEEKS,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
      }),
      entryPoint: spec.entryPoint,
      command: spec.command,
      workingDirectory: spec.workingDirectory,
      environment: {
        CONTENT_BUCKET: props.bucket.bucketName,
        OUT_DIR: OUT,
        AWS_REGION: this.region,
        AWS_DEFAULT_REGION: this.region,
        ...spec.environment,
      },
      secrets,
    });

    if (secrets) {
      taskDefinition.obtainExecutionRole().addToPrincipalPolicy(
        new iam.PolicyStatement({
          actions: ["kms:Decrypt"],
          resources: [this.formatArn({ service: "kms", resource: "key", resourceName: "*" })],
          conditions: { StringEquals: { "kms:ViaService": `ssm.${this.region}.amazonaws.com` } },
        }),
      );
    }

    const role = taskDefinition.taskRole;
    role.addToPrincipalPolicy(
      new iam.PolicyStatement({
        actions: ["s3:ListBucket"],
        resources: [props.bucket.bucketArn],
        conditions: { StringLike: { "s3:prefix": spec.s3Prefixes.map((p) => `${p}/*`) } },
      }),
    );
    role.addToPrincipalPolicy(
      new iam.PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"],
        resources: spec.s3Prefixes.map((p) => props.bucket.arnForObjects(`${p}/*`)),
      }),
    );
    if (name === "youtube") {
      role.addToPrincipalPolicy(
        new iam.PolicyStatement({ actions: ["s3:PutObject"], resources: [props.bucket.arnForObjects("out/*/youtube_embed.json")] }),
      );
    }
    if (name === "agents") {
      role.addToPrincipalPolicy(
        new iam.PolicyStatement({ actions: ["s3:DeleteObject"], resources: [props.bucket.arnForObjects("episodes/*")] }),
      );
      role.addToPrincipalPolicy(
        new iam.PolicyStatement({
          actions: ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
          resources: [
            ...BEDROCK_REGIONS.map((region) => `arn:${this.partition}:bedrock:${region}::foundation-model/*`),
            `arn:${this.partition}:bedrock:us-east-1:${this.account}:inference-profile/*`,
          ],
        }),
      );
    }
    if (name === "voice") {
      role.addToPrincipalPolicy(new iam.PolicyStatement({ actions: ["polly:SynthesizeSpeech"], resources: ["*"] }));
    }

    const run = (id: string, provider: "FARGATE_SPOT" | "FARGATE") =>
      new tasks.EcsRunTask(this, `${id}-${name}`, {
        integrationPattern: sfn.IntegrationPattern.RUN_JOB,
        cluster,
        taskDefinition,
        launchTarget: new tasks.EcsFargateLaunchTarget({
          platformVersion: ecs.FargatePlatformVersion.LATEST,
          capacityProviderOptions: tasks.CapacityProviderOptions.custom([{ capacityProvider: provider, weight: 1 }]),
        }),
        assignPublicIp: true,
        subnets: { subnets: [props.vpc.publicSubnets[0]] },
        securityGroups: [sg],
        containerOverrides: [
          {
            containerDefinition: container,
            environment: [
              { name: "DATE", value: sfn.JsonPath.stringAt("$.date") },
              ...(name === "youtube"
                ? [{ name: "PIPELINE_RUN_ID", value: sfn.JsonPath.stringAt("$$.Execution.Name") }]
                : []),
            ],
          },
        ],
        resultPath: sfn.JsonPath.DISCARD,
      });
    return { spot: run("RunSpot", "FARGATE_SPOT"), onDemand: run("RunOnDemand", "FARGATE") };
  }
}
