"""Architecture diagrams for newsroom-ai.

Run from the repo root:
    uv run --native-tls --with diagrams --with pillow python docs/architecture/diagrams.py

Writes PNG + SVG for system-overview, daily-pipeline and ci-cd next to this file.
Needs Graphviz (`dot`) on PATH.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != Path(__file__).resolve().parent]

from diagrams import Cluster, Diagram, Edge
from diagrams.aws.compute import ECR, EC2, Fargate
from diagrams.aws.cost import Budgets
from diagrams.aws.devtools import Cloudshell
from diagrams.aws.integration import EventbridgeScheduler, SNS, StepFunctions
from diagrams.aws.management import Cloudwatch, ParameterStore, SystemsManagerRunCommand
from diagrams.aws.management import SystemsManager
from diagrams.aws.ml import Bedrock, Polly
from diagrams.aws.security import IAMRole
from diagrams.aws.storage import S3
from diagrams.custom import Custom
from diagrams.onprem.ci import GithubActions
from diagrams.onprem.client import User, Users
from diagrams.onprem.container import Docker
from diagrams.onprem.vcs import Github
from diagrams.programming.framework import FastAPI, NextJs
from diagrams.saas.cdn import Cloudflare

OUT = Path(__file__).resolve().parent
ICONS = Path(tempfile.mkdtemp(prefix="nr-icons-"))

C_USER = "#1565C0"
C_PIPE = "#E65100"
C_CICD = "#6A1B9A"
C_DATA = "#2E7D32"
C_EXT = "#757575"
FONT = "Helvetica"

GRAPH = {
    "fontname": FONT,
    "fontsize": "30",
    "labelloc": "t",
    "pad": "0.5",
    "nodesep": "0.55",
    "ranksep": "1.0",
    "splines": "spline",
    "dpi": "200",
    "bgcolor": "white",
    "compound": "true",
}
NODE = {"fontname": FONT, "fontsize": "13", "fontcolor": "#222222"}
EDGE = {"fontname": FONT, "fontsize": "11", "penwidth": "1.8"}


def edge(kind: str, label: str = "", **kw) -> Edge:
    color, style = {
        "user": (C_USER, "solid"),
        "pipe": (C_PIPE, "solid"),
        "cicd": (C_CICD, "solid"),
        "data": (C_DATA, "dashed"),
        "ext": (C_EXT, "dotted"),
    }[kind]
    kw.setdefault("style", style)
    return Edge(label=label, color=color, fontcolor=color, **kw)


def box(label: str, bg: str, border: str, fontsize: str = "15", style: str = "rounded") -> dict:
    return {
        "label": label, "style": f"{style},filled", "fillcolor": bg, "color": border,
        "fontname": FONT, "fontsize": fontsize, "fontcolor": "#222222", "labeljust": "l",
        "penwidth": "1.6", "margin": "18",
    }


AWS_CLOUD = box("AWS Cloud", "#FFFFFF", "#232F3E", "17", "rounded")
REGION = box("Region us-east-1", "#FFFFFF", "#00A4A6", "16", "rounded,dashed")
VPC = box("VPC  (1 AZ, no NAT, no inbound rules)", "#F4FBF4", "#248814", "15")
SUBNET = box("Public subnet", "#EAF6E8", "#248814", "14")
SERVERLESS = box("Serverless pipeline", "#FFF6EC", "#ED7100", "15")
FARGATE = box("ECS Fargate tasks (ARM64, Spot with on-demand fallback)", "#FFFFFF", "#ED7100", "13", "rounded,dashed")
DATA = box("Data and secrets", "#F3F9F1", "#3F8624", "15")
AI = box("AI services (Bedrock, Polly)", "#F5F0FA", "#8C4FFF", "15")
OPS = box("Operations", "#F5F5F5", "#7D8998", "15")
EC2BOX = box("EC2 t4g.micro host: Docker Compose (internal network)", "#FFFFFF", "#ED7100", "13", "rounded,dashed")
USERS = box("Users", "#EEF4FB", "#1565C0", "15")
GITHUB = box("GitHub", "#F3EEF8", "#6A1B9A", "15")
CLOUDFLARE = box("Cloudflare (free plan)", "#FFF4E8", "#F38020", "15")
EXTERNAL = box("External services", "#F7F7F7", "#757575", "15")
LANGGRAPH = box("LangGraph state graph (agents task)", "#FFFFFF", "#00796B", "13", "rounded,dashed")


def make_icon(name: str, bg: str, glyph: str) -> str:
    from PIL import Image, ImageDraw, ImageFont

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 16, size - 16, size - 16), radius=52, fill=bg)
    if glyph == "play":
        d.polygon([(100, 78), (100, 178), (186, 128)], fill="white")
    elif glyph == "rss":
        d.ellipse((74, 154, 102, 182), fill="white")
        d.arc((46, 90, 178, 222), 270, 360, fill="white", width=18)
        d.arc((16, 40, 232, 256), 270, 360, fill="white", width=18)
    else:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 120 if len(glyph) < 3 else 84)
        except OSError:
            font = ImageFont.load_default()
        d.text((size / 2, size / 2), glyph, fill="white", font=font, anchor="mm")
    path = ICONS / f"{name}.png"
    img.save(path)
    return str(path)


def custom(label: str, name: str, bg: str, glyph: str) -> Custom:
    return Custom(label, make_icon(name, bg, glyph))


STEP = box("step", "#FFFFFF", "#ED7100", "14")
PAR = box("par", "#F1F8F7", "#6A1B9A", "12", "rounded,dashed")


def gb(base: dict, label: str) -> dict:
    return {**base, "label": label}


def legend() -> None:
    with Cluster("Legend", graph_attr=box("Legend", "#FFFFFF", "#BDBDBD", "13")):
        for kind, text in [
            ("user", "User traffic"),
            ("pipe", "Daily pipeline"),
            ("cicd", "CI/CD and admin"),
            ("data", "Data and secrets"),
            ("ext", "External calls"),
        ]:
            a = Custom(text, make_icon("blank", "#FFFFFF00", " "), width="0.05", height="0.5", labelloc="b")
            b = Custom("", make_icon("blank", "#FFFFFF00", " "), width="0.05", height="0.05")
            a >> edge(kind, penwidth="2.4") >> b


def render(name: str, title: str, build, direction: str = "LR", extra: dict | None = None) -> None:
    graph = {**GRAPH, **(extra or {})}
    for fmt in ("png", "svg"):
        with Diagram(
            title, filename=str(OUT / name), outformat=fmt, show=False, direction=direction,
            graph_attr=graph, node_attr=NODE, edge_attr=EDGE,
        ):
            build()


def system_overview() -> None:
    with Cluster("Users", graph_attr=USERS):
        visitors = Users("Website visitors")
        admin = User("hamid (admin)")
    viewers = Users("YouTube viewers")

    with Cluster("GitHub", graph_attr=GITHUB):
        repo = Github("Hamidreza59/\nnewsroom-ai")
        actions = GithubActions("Actions\nCI + deploy")

    with Cluster("Cloudflare (free plan)", graph_attr=CLOUDFLARE):
        cf = Cloudflare("DNS, TLS, CDN\naeqora.ai + Tunnel")
    zoho = custom("Zoho Mail\nhello@aeqora.ai (MX)", "zoho", "#C8202F", "Z")

    with Cluster("External services", graph_attr=EXTERNAL):
        feeds = custom("RSS feeds +\nHacker News", "rss", "#F26522", "rss")
        yahoo = custom("Yahoo chart API", "yahoo", "#5F01D1", "Y!")
        yt = custom("YouTube", "yt", "#FF0000", "play")

    with Cluster("AWS Cloud", graph_attr=AWS_CLOUD):
        with Cluster("Region us-east-1", graph_attr=REGION):
            oidc = IAMRole("OIDC deploy role\n(main branch only)")
            with Cluster("Orchestration and operations", graph_attr=gb(SERVERLESS, "Orchestration and operations")):
                sched = EventbridgeScheduler("Scheduler\nMon-Fri 17:30 ET")
                sfn = StepFunctions("Step Functions\nnewsroom-daily")
                sns = SNS("SNS email\nto hello@aeqora.ai")
                cw = Cloudwatch("CloudWatch Logs\n14 days")
                budget = Budgets("Budget $25\nalert at $20")
            with Cluster("VPC (1 AZ, no NAT, no inbound rules): public subnet", graph_attr=VPC):
                fargate = Fargate("5 Fargate tasks (Spot)\nagents, voice, studio,\npublisher, youtube")
                with Cluster("EC2 t4g.micro: Docker Compose", graph_attr=EC2BOX):
                    tunnel = Docker("cloudflared")
                    web = NextJs("web :3000")
                    api = FastAPI("api :8000")
                    mcp = custom("mcp :8765", "mcp", "#00796B", "MCP")
            with Cluster("AI services", graph_attr=AI):
                bedrock = Bedrock("Bedrock\nHaiku 4.5 + Qwen3 VL")
                polly = Polly("Polly generative")
            with Cluster("Data and secrets", graph_attr=DATA):
                s3 = S3("S3 content bucket\nout/ episodes/ state/ deploy/")
                ecr = ECR("ECR (8 repos)")
                ssm = ParameterStore("SSM Parameter Store\n/newsroom/*")
    visitors >> edge("user", "HTTPS") >> cf
    cf >> edge("user", "Tunnel") >> tunnel
    tunnel >> edge("user") >> web
    tunnel >> edge("user") >> api
    api >> edge("user", "MCP") >> mcp
    yt >> edge("user", "watch") >> viewers
    cf >> edge("ext", "MX") >> zoho

    admin >> edge("cicd", "PR / merge") >> repo
    repo >> edge("cicd") >> actions
    actions >> edge("cicd", "OIDC") >> oidc
    oidc >> edge("cicd", "images") >> ecr
    oidc >> edge("cicd", "compose, restart") >> s3
    ecr >> edge("data", "pull") >> tunnel
    s3 >> edge("data", "sync /10 min") >> api
    ssm >> edge("data", "tunnel token") >> tunnel

    sched >> edge("pipe") >> sfn
    sfn >> edge("pipe", "RunTask") >> fargate
    fargate >> edge("ext", "news") >> feeds
    fargate >> edge("ext", "quotes") >> yahoo
    fargate >> edge("ext", "private upload") >> yt
    fargate >> edge("pipe", "LLM") >> bedrock
    fargate >> edge("pipe", "TTS") >> polly
    fargate >> edge("data", "episodes/, out/") >> s3
    for n in (feeds, yahoo, yt):
        polly >> Edge(style="invis") >> n
    sfn >> edge("pipe", "status") >> sns
    legend()


def daily_pipeline() -> None:
    sched = EventbridgeScheduler("EventBridge Scheduler\ncron(30 17 ? * MON-FRI)\nAmerica/New_York")
    with Cluster("sfn", graph_attr=gb(SERVERLESS, "Step Functions: newsroom-daily (Standard, 2 h timeout)")):
        sfn = StepFunctions("State machine\nSetDate, then 5 steps")
        spot = Fargate("Each step runs on\nFargate Spot")
        ond = Fargate("On failure: retry on\non-demand Fargate")
        spot >> edge("pipe", "catch", style="dashed") >> ond
    sched >> edge("pipe", "start") >> sfn
    sfn >> edge("pipe") >> spot

    with Cluster("s3", graph_attr=gb(DATA, "S3 content bucket (handoff via episodes/<date>/, 14-day lifecycle)")):
        ep = S3("episodes/<date>/")
        db = S3("state/newsroom.db")
        out = S3("out/ (live site)")

    with Cluster("a", graph_attr=gb(STEP, "1  agents task  (1 vCPU / 2 GB)")):
        with Cluster("lg", graph_attr=LANGGRAPH):
            mkt = custom("market\nsnapshot", "mk", "#00796B", "$")
            with Cluster("par", graph_attr=gb(PAR, "desks in parallel")):
                d_fin = custom("finance desk", "d1", "#00897B", "FIN")
                d_ai = custom("AI desk", "d2", "#00897B", "AI")
                d_bio = custom("biotech desk", "d3", "#00897B", "BIO")
            analyst = custom("market analyst", "an", "#00897B", "MKT")
            assign = custom("assignment editor\n(deterministic)", "as", "#00695C", "ASG")
            writer = custom("scriptwriter", "wr", "#00695C", "SCR")
            dive = custom("Theo deep dive", "dv", "#00695C", "DD")
            seg = custom("hook, explainer,\nquiz", "sg", "#00695C", "H/E/Q")
            editor = custom("editor guardrails\n+ political filter", "ed", "#004D40", "EDT")
            gate = custom("package +\nreview gate", "rg", "#004D40", "PKG")
            mkt >> d_fin >> assign
            mkt >> d_ai >> assign
            mkt >> d_bio >> assign
            mkt >> analyst >> writer
            assign >> writer
            assign >> dive
            writer >> seg >> editor
            dive >> editor
            editor >> Edge(label="revise (max 2)", style="dashed", color="#004D40", fontcolor="#004D40", fontname=FONT, fontsize="11") >> writer
            editor >> gate
        mcp_stdio = custom("MCP server (stdio)\nRAG over SQLite", "mc", "#00796B", "MCP")
        bedrock = Bedrock("Bedrock\nHaiku 4.5 / Qwen3 VL")
    with Cluster("v", graph_attr=gb(STEP, "2  voice task  (1 vCPU / 2 GB)")):
        voice = Fargate("Captions, lip-sync,\nintro sting, 5 min cap")
        polly = Polly("Polly generative\nRuth / Matthew / Stephen")
    with Cluster("s", graph_attr=gb(STEP, "3  studio task  (4 vCPU / 8 GB)")):
        studio = custom("Remotion render:\nshow, Short, thumbnail", "rm", "#0B84F3", "REM")
    with Cluster("p", graph_attr=gb(STEP, "4  publisher task  (0.5 vCPU / 1 GB)")):
        pub = Fargate("Site post + feed")
    with Cluster("y", graph_attr=gb(STEP, "5  youtube task  (0.5 vCPU / 1 GB)")):
        yt_task = Fargate("Private upload, thumbnail,\ncaptions, playlists")
    ssm = ParameterStore("SSM SecureStrings\n/newsroom/youtube/*")
    yt_api = custom("YouTube\nData API", "yt", "#FF0000", "play")
    feeds = custom("RSS feeds +\nHacker News", "rss", "#F26522", "rss")
    yahoo = custom("Yahoo chart API", "yahoo", "#5F01D1", "Y!")
    sns = SNS("SNS email\nsuccess / failure")

    spot >> edge("pipe", "RunTask 1") >> mkt
    feeds >> edge("ext") >> mcp_stdio
    yahoo >> edge("ext") >> mcp_stdio
    mcp_stdio >> edge("data", "tools") >> mkt
    bedrock >> edge("ext", "LLM calls") >> writer
    gate >> edge("data", "package.json") >> ep
    gate >> edge("data", "state") >> db
    ep >> edge("data", "pull") >> voice
    voice >> edge("pipe", "2") >> studio
    voice >> edge("ext", "TTS") >> polly
    studio >> edge("pipe", "3") >> pub
    pub >> edge("pipe", "4") >> yt_task
    pub >> edge("data", "site content") >> out
    ssm >> edge("data") >> yt_task
    yt_task >> edge("ext", "upload (private)") >> yt_api
    yt_task >> edge("pipe", "done") >> sns
    legend()


def ci_cd() -> None:
    dev = User("hamid")
    with Cluster("gh", graph_attr=GITHUB):
        pr = Github("Pull request")
        checks = GithubActions(
            "PR checks (path-filtered)\npython: pytest + ruff\nweb: typecheck, build, image\n+ favicon check\nstudio: typecheck\ninfra: test, typecheck, cdk synth\npipeline-images: arm64 build, no push")
        main = Github("main")
        with Cluster("dw", graph_attr=gb(PAR, "deploy workflow (push to main, arm64 runners)")):
            changes = GithubActions("changes\npath diff")
            build_site = GithubActions("build web, api, mcp\n+ push to ECR")
            upload = GithubActions("upload\ncompose.prod.yml")
            restart = GithubActions("SSM send-command\nrestart stack")
            build_pipe = GithubActions("build agents, voice, studio,\npublisher, youtube\n+ push to ECR")

    with Cluster("AWS Cloud", graph_attr=AWS_CLOUD):
        with Cluster("Region us-east-1", graph_attr=REGION):
            role = IAMRole("Deploy role\nOIDC, immutable sub,\nmain branch only")
            ecr = ECR("ECR newsroom/*\n:sha + :latest")
            s3 = S3("S3 deploy/\ncompose.prod.yml")
            runcmd = SystemsManager("SSM Run Command\nAWS-RunShellScript")
            with Cluster("ec2", graph_attr=gb(EC2BOX, "EC2 host")):
                host = EC2("newsroom-compose\nsystemd service")
                site = Docker("web, api, mcp,\ncloudflared")
            tasks = Fargate("Fargate pipeline tasks\n(pull :latest at next run)")
            cfn = custom("CloudFormation\nLaunch + Pipeline stacks", "cfn", "#E7157B", "CFN")
    shell = Cloudshell("AWS CloudShell\ncdk deploy (manual)")

    dev >> edge("cicd", "branch + PR") >> pr
    pr >> edge("cicd", "runs") >> checks
    pr >> edge("cicd", "merge") >> main
    main >> edge("cicd", "push") >> changes
    changes >> edge("cicd", "site changed") >> build_site
    changes >> edge("cicd", "service changed") >> build_pipe
    build_site >> edge("cicd") >> upload >> edge("cicd") >> restart
    build_site >> edge("cicd", "OIDC") >> role
    build_pipe >> edge("cicd", "OIDC") >> role
    role >> edge("cicd", "push images") >> ecr
    role >> edge("cicd", "put") >> s3
    role >> edge("cicd", "SendCommand") >> runcmd
    runcmd >> edge("cicd", "restart") >> host
    ecr >> edge("data", "docker pull") >> host
    s3 >> edge("data", "fetch compose") >> host
    host >> edge("data") >> site
    ecr >> edge("data", "pull at run") >> tasks
    dev >> edge("cicd", "infra changes") >> shell
    shell >> edge("cicd", "synth + deploy") >> cfn
    legend()


if __name__ == "__main__":
    render("system-overview", "newsroom-ai: system overview", system_overview, extra={"ranksep": "1.1", "nodesep": "0.5"})
    render("daily-pipeline", "newsroom-ai: daily pipeline (Mon-Fri 17:30 ET)", daily_pipeline)
    render("ci-cd", "newsroom-ai: CI/CD and infrastructure deploy", ci_cd)
    print("wrote diagrams to", OUT)
