import * as cdk from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { describe, expect, it } from "vitest";
import { NewsroomLaunchStack, NewsroomLaunchStackProps } from "../lib/newsroom-launch-stack";

const defaults: NewsroomLaunchStackProps = {
  env: { region: "us-east-1" },
  instanceType: "t4g.micro",
  budgetEmail: "test@example.com",
  monthlyBudgetUsd: 25,
  githubRepo: "Hamidreza59/newsroom-ai",
  githubSubPrefix: "repo:Hamidreza59@8699424/newsroom-ai@1470544678",
  githubBranch: "main",
  domain: "aeqora.ai",
  createOidcProvider: true,
};

function build(overrides: Partial<NewsroomLaunchStackProps> = {}) {
  const app = new cdk.App();
  const stack = new NewsroomLaunchStack(app, "Test", { ...defaults, ...overrides });
  return Template.fromStack(stack);
}

describe("AMI pinning", () => {
  it("uses the literal AMI id when amiId is set", () => {
    const t = build({ amiId: "ami-09ba92f973adb6794" });
    const [instance] = Object.values(t.findResources("AWS::EC2::Instance"));
    expect(instance.Properties.ImageId).toBe("ami-09ba92f973adb6794");
  });

  it("falls back to the SSM-resolved AMI when amiId is unset", () => {
    const t = build();
    const [instance] = Object.values(t.findResources("AWS::EC2::Instance"));
    expect(instance.Properties.ImageId).toEqual({ Ref: expect.stringContaining("SsmParameterValue") });
  });
});

describe("NewsroomLaunchStack", () => {
  const template = build();

  it("has no NAT gateway, load balancer or Elastic IP", () => {
    template.resourceCountIs("AWS::EC2::NatGateway", 0);
    template.resourceCountIs("AWS::ElasticLoadBalancingV2::LoadBalancer", 0);
    template.resourceCountIs("AWS::EC2::EIP", 0);
    template.resourceCountIs("AWS::EC2::VPCEndpoint", 0);
  });

  it("uses a single public subnet", () => {
    template.resourceCountIs("AWS::EC2::Subnet", 1);
    template.hasResourceProperties("AWS::EC2::Subnet", { MapPublicIpOnLaunch: true });
  });

  it("instance security group has no ingress rules", () => {
    const groups = template.findResources("AWS::EC2::SecurityGroup");
    for (const group of Object.values(groups)) {
      expect(group.Properties.SecurityGroupIngress ?? []).toEqual([]);
    }
    template.resourceCountIs("AWS::EC2::SecurityGroupIngress", 0);
  });

  it("requires IMDSv2 and uses an encrypted 20 GB gp3 root volume on Graviton", () => {
    template.hasResourceProperties("AWS::EC2::LaunchTemplate", {
      LaunchTemplateData: { MetadataOptions: { HttpTokens: "required" } },
    });
    template.hasResourceProperties("AWS::EC2::Instance", {
      InstanceType: "t4g.micro",
      Monitoring: false,
      BlockDeviceMappings: [
        { DeviceName: "/dev/xvda", Ebs: Match.objectLike({ VolumeSize: 20, VolumeType: "gp3", Encrypted: true }) },
      ],
      NetworkInterfaces: [Match.objectLike({ AssociatePublicIpAddress: true })],
    });
    const params = JSON.stringify(template.toJSON().Parameters);
    expect(params).toContain("arm64");
  });

  it("content bucket is private, versioned and retained", () => {
    template.hasResource("AWS::S3::Bucket", {
      DeletionPolicy: "Retain",
      Properties: {
        PublicAccessBlockConfiguration: {
          BlockPublicAcls: true,
          BlockPublicPolicy: true,
          IgnorePublicAcls: true,
          RestrictPublicBuckets: true,
        },
        VersioningConfiguration: { Status: "Enabled" },
        BucketEncryption: Match.objectLike({
          ServerSideEncryptionConfiguration: [
            Match.objectLike({ ServerSideEncryptionByDefault: { SSEAlgorithm: "AES256" } }),
          ],
        }),
        LifecycleConfiguration: {
          Rules: [
            Match.objectLike({ NoncurrentVersionExpiration: { NoncurrentDays: 30 } }),
            Match.objectLike({ Prefix: "episodes/", ExpirationInDays: 14, Status: "Enabled" }),
          ],
        },
      },
    });
    template.hasResourceProperties("AWS::S3::BucketPolicy", {
      PolicyDocument: {
        Statement: Match.arrayWith([
          Match.objectLike({ Effect: "Deny", Condition: { Bool: { "aws:SecureTransport": "false" } } }),
        ]),
      },
    });
  });

  it("creates eight retained, scanned ECR repositories", () => {
    template.resourceCountIs("AWS::ECR::Repository", 8);
    for (const name of ["web", "api", "mcp", "agents", "voice", "studio", "publisher", "youtube"]) {
      template.hasResource("AWS::ECR::Repository", {
        DeletionPolicy: "Retain",
        Properties: {
          RepositoryName: `newsroom/${name}`,
          ImageScanningConfiguration: { ScanOnPush: true },
        },
      });
    }
  });

  it("keeps only the last 2 images of each pipeline service", () => {
    for (const name of ["agents", "voice", "studio", "publisher", "youtube"]) {
      template.hasResourceProperties("AWS::ECR::Repository", {
        RepositoryName: `newsroom/${name}`,
        LifecyclePolicy: { LifecyclePolicyText: Match.stringLikeRegexp('"countNumber":2') },
      });
    }
  });

  it("instance role pulls only the site images", () => {
    const policies = JSON.stringify(template.findResources("AWS::IAM::Policy").InstanceRoleDefaultPolicy1531605C);
    expect(policies).not.toContain("Repoagents");
  });

  it("keeps the instance and bucket logical ids stable", () => {
    expect(Object.keys(template.findResources("AWS::EC2::Instance"))).toEqual(["HostB4E45AD73e20fcaf4f58995e"]);
    expect(Object.keys(template.findResources("AWS::S3::Bucket"))).toEqual(["ContentBucket52D4B12C"]);
  });

  it("creates the monthly budget with 80% actual and 100% forecasted alerts", () => {
    template.hasResourceProperties("AWS::Budgets::Budget", {
      Budget: Match.objectLike({
        BudgetType: "COST",
        TimeUnit: "MONTHLY",
        BudgetLimit: { Amount: 25, Unit: "USD" },
      }),
      NotificationsWithSubscribers: [
        Match.objectLike({
          Notification: Match.objectLike({ NotificationType: "ACTUAL", Threshold: 80 }),
          Subscribers: [{ SubscriptionType: "EMAIL", Address: "test@example.com" }],
        }),
        Match.objectLike({
          Notification: Match.objectLike({ NotificationType: "FORECASTED", Threshold: 100 }),
        }),
      ],
    });
  });

  it("honours the budget limit prop", () => {
    build({ monthlyBudgetUsd: 35 }).hasResourceProperties("AWS::Budgets::Budget", {
      Budget: Match.objectLike({ BudgetLimit: { Amount: 35, Unit: "USD" } }),
    });
  });

  it("pins the deploy role trust to the OIDC subject and branch", () => {
    template.hasResourceProperties("AWS::IAM::Role", {
      AssumeRolePolicyDocument: {
        Statement: [
          Match.objectLike({
            Action: "sts:AssumeRoleWithWebIdentity",
            Condition: {
              StringEquals: {
                "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                "token.actions.githubusercontent.com:sub": "repo:Hamidreza59@8699424/newsroom-ai@1470544678:ref:refs/heads/main",
              },
            },
          }),
        ],
      },
    });
  });

  it("limits ssm:SendCommand to AWS-RunShellScript and this instance", () => {
    const policies = template.findResources("AWS::IAM::Policy");
    const statements = Object.values(policies).flatMap((p) => p.Properties.PolicyDocument.Statement);
    const send = statements.filter((s: { Action: string | string[] }) =>
      [s.Action].flat().includes("ssm:SendCommand"),
    );
    expect(send).toHaveLength(1);
    const resources = JSON.stringify(send[0].Resource);
    expect(resources).toContain("document/AWS-RunShellScript");
    expect(resources).toContain("instance/");
    expect(send[0].Resource).toHaveLength(2);
  });

  it("can reuse an existing GitHub OIDC provider", () => {
    const reuse = build({ createOidcProvider: false });
    reuse.resourceCountIs("AWS::IAM::OIDCProvider", 0);
    template.resourceCountIs("AWS::IAM::OIDCProvider", 1);
  });

  it("applies a custom instance type", () => {
    build({ instanceType: "t4g.small" }).hasResourceProperties("AWS::EC2::Instance", {
      InstanceType: "t4g.small",
    });
  });

  it("exports the identifiers needed for deployment", () => {
    const outputs = Object.keys(template.toJSON().Outputs);
    expect(outputs).toEqual(
      expect.arrayContaining(["InstanceId", "ContentBucketName", "DeployRoleArn", "RepoUriweb", "RepoUriapi", "RepoUrimcp", "RepoUriagents", "RepoUriyoutube"]),
    );
  });
});
