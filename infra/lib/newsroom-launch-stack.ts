import * as fs from "node:fs";
import * as path from "node:path";
import * as cdk from "aws-cdk-lib";
import * as budgets from "aws-cdk-lib/aws-budgets";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as iam from "aws-cdk-lib/aws-iam";
import * as s3 from "aws-cdk-lib/aws-s3";
import { Construct } from "constructs";

export interface NewsroomLaunchStackProps extends cdk.StackProps {
  instanceType: string;
  budgetEmail: string;
  monthlyBudgetUsd: number;
  githubRepo: string;
  githubSubPrefix: string;
  githubBranch: string;
  domain: string;
  createOidcProvider: boolean;
  amiId?: string;
}

export const PIPELINE_SERVICES = ["agents", "voice", "studio", "publisher", "youtube"] as const;
export type PipelineService = (typeof PIPELINE_SERVICES)[number];
const SITE_REPOSITORIES = ["web", "api", "mcp"] as const;
const REPOSITORIES = [...SITE_REPOSITORIES, ...PIPELINE_SERVICES] as const;
const OIDC_HOST = "token.actions.githubusercontent.com";

export class NewsroomLaunchStack extends cdk.Stack {
  readonly vpc: ec2.IVpc;
  readonly bucket: s3.IBucket;
  readonly pipelineRepos: Record<PipelineService, ecr.IRepository>;

  constructor(scope: Construct, id: string, props: NewsroomLaunchStackProps) {
    super(scope, id, props);

    const bucket = new s3.Bucket(this, "ContentBucket", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      versioned: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
      lifecycleRules: [
        {
          noncurrentVersionExpiration: cdk.Duration.days(30),
          abortIncompleteMultipartUploadAfter: cdk.Duration.days(7),
        },
        {
          id: "expire-episodes",
          prefix: "episodes/",
          expiration: cdk.Duration.days(14),
          noncurrentVersionExpiration: cdk.Duration.days(1),
        },
      ],
    });

    const repos = Object.fromEntries(
      REPOSITORIES.map((name) => [
        name,
        new ecr.Repository(this, `Repo-${name}`, {
          repositoryName: `newsroom/${name}`,
          imageScanOnPush: true,
          removalPolicy: cdk.RemovalPolicy.RETAIN,
          emptyOnDelete: false,
          lifecycleRules: [
            (PIPELINE_SERVICES as readonly string[]).includes(name)
              ? { description: "Keep the last 2 images", maxImageCount: 2 }
              : { description: "Keep the last 10 images", maxImageCount: 10 },
          ],
        }),
      ]),
    ) as Record<(typeof REPOSITORIES)[number], ecr.Repository>;

    const vpc = new ec2.Vpc(this, "Vpc", {
      maxAzs: 1,
      natGateways: 0,
      restrictDefaultSecurityGroup: true,
      subnetConfiguration: [{ name: "public", subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24 }],
    });

    this.vpc = vpc;
    this.bucket = bucket;
    this.pipelineRepos = Object.fromEntries(
      PIPELINE_SERVICES.map((name) => [name, repos[name]]),
    ) as unknown as Record<PipelineService, ecr.IRepository>;

    const securityGroup = new ec2.SecurityGroup(this, "InstanceSg", {
      vpc,
      description: "Newsroom host: no inbound, outbound only (Cloudflare Tunnel and SSM)",
      allowAllOutbound: true,
    });

    const role = new iam.Role(this, "InstanceRole", {
      assumedBy: new iam.ServicePrincipal("ec2.amazonaws.com"),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName("AmazonSSMManagedInstanceCore")],
    });
    SITE_REPOSITORIES.forEach((name) => repos[name].grantPull(role));
    role.addToPolicy(
      new iam.PolicyStatement({
        actions: ["s3:ListBucket"],
        resources: [bucket.bucketArn],
      }),
    );
    role.addToPolicy(
      new iam.PolicyStatement({
        actions: ["s3:GetObject"],
        resources: [bucket.arnForObjects("*")],
      }),
    );
    role.addToPolicy(
      new iam.PolicyStatement({
        actions: ["ssm:GetParameter"],
        resources: [this.formatArn({ service: "ssm", resource: "parameter", resourceName: "newsroom/*" })],
      }),
    );
    role.addToPolicy(
      new iam.PolicyStatement({
        actions: ["kms:Decrypt"],
        resources: [this.formatArn({ service: "kms", resource: "key", resourceName: "*" })],
        conditions: { StringEquals: { "kms:ViaService": `ssm.${this.region}.amazonaws.com` } },
      }),
    );

    const userData = ec2.UserData.forLinux();
    userData.addCommands(
      `BUCKET=${bucket.bucketName}`,
      `REGION=${this.region}`,
      `ECR_REGISTRY=${this.account}.dkr.ecr.${this.region}.${this.urlSuffix}`,
      fs.readFileSync(path.join(__dirname, "user-data.sh"), "utf8"),
    );

    const machineImage = props.amiId
      ? ec2.MachineImage.genericLinux({ [this.region]: props.amiId })
      : ec2.MachineImage.latestAmazonLinux2023({ cpuType: ec2.AmazonLinuxCpuType.ARM_64 });

    const instance = new ec2.Instance(this, "Host", {
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
      instanceType: new ec2.InstanceType(props.instanceType),
      machineImage,
      securityGroup,
      role,
      userData,
      userDataCausesReplacement: true,
      requireImdsv2: true,
      detailedMonitoring: false,
      associatePublicIpAddress: true,
      blockDevices: [
        {
          deviceName: "/dev/xvda",
          volume: ec2.BlockDeviceVolume.ebs(20, {
            volumeType: ec2.EbsDeviceVolumeType.GP3,
            encrypted: true,
            deleteOnTermination: true,
          }),
        },
      ],
    });
    cdk.Tags.of(instance).add("Name", "newsroom-host");

    new budgets.CfnBudget(this, "MonthlyBudget", {
      budget: {
        budgetName: "newsroom-monthly",
        budgetType: "COST",
        timeUnit: "MONTHLY",
        budgetLimit: { amount: props.monthlyBudgetUsd, unit: "USD" },
      },
      notificationsWithSubscribers: [
        { type: "ACTUAL", threshold: 80 },
        { type: "FORECASTED", threshold: 100 },
      ].map(({ type, threshold }) => ({
        notification: {
          notificationType: type,
          comparisonOperator: "GREATER_THAN",
          threshold,
          thresholdType: "PERCENTAGE",
        },
        subscribers: [{ subscriptionType: "EMAIL", address: props.budgetEmail }],
      })),
    });

    const providerArn = props.createOidcProvider
      ? new iam.CfnOIDCProvider(this, "GithubOidc", {
          url: `https://${OIDC_HOST}`,
          clientIdList: ["sts.amazonaws.com"],
        }).attrArn
      : `arn:${this.partition}:iam::${this.account}:oidc-provider/${OIDC_HOST}`;

    const deployRole = new iam.Role(this, "DeployRole", {
      description: `GitHub Actions deploy role for ${props.githubRepo}@${props.githubBranch}`,
      maxSessionDuration: cdk.Duration.hours(1),
      assumedBy: new iam.FederatedPrincipal(
        providerArn,
        {
          StringEquals: {
            [`${OIDC_HOST}:aud`]: "sts.amazonaws.com",
            [`${OIDC_HOST}:sub`]: `${props.githubSubPrefix}:ref:refs/heads/${props.githubBranch}`,
          },
        },
        "sts:AssumeRoleWithWebIdentity",
      ),
    });
    Object.values(repos).forEach((repo) => repo.grantPullPush(deployRole));
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["s3:PutObject"],
        resources: [bucket.arnForObjects("deploy/*")],
      }),
    );
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["ssm:SendCommand"],
        resources: [
          this.formatArn({ service: "ssm", account: "", resource: "document", resourceName: "AWS-RunShellScript" }),
          this.formatArn({ service: "ec2", resource: "instance", resourceName: instance.instanceId }),
        ],
      }),
    );
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["ssm:GetCommandInvocation"],
        resources: ["*"],
      }),
    );

    new cdk.CfnOutput(this, "InstanceId", { value: instance.instanceId });
    new cdk.CfnOutput(this, "ContentBucketName", { value: bucket.bucketName });
    new cdk.CfnOutput(this, "DeployRoleArn", { value: deployRole.roleArn });
    new cdk.CfnOutput(this, "Domain", { value: props.domain });
    REPOSITORIES.forEach((name) =>
      new cdk.CfnOutput(this, `RepoUri-${name}`, { value: repos[name].repositoryUri }),
    );
  }
}
