from __future__ import annotations

from pathlib import Path
import math
import textwrap

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "demo_video"
OUT_FILE = OUT_DIR / "imperion-ai-automation-demo.mp4"
W, H, FPS = 1280, 720, 12


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/seguisb.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


F16, F18, F20, F22, F26, F32, F42 = font(16), font(18), font(20), font(22), font(26, True), font(32, True), font(42, True)

COLORS = {
    "bg": "#f4f6f8",
    "panel": "#ffffff",
    "soft": "#eef2f6",
    "ink": "#17202a",
    "muted": "#65717d",
    "line": "#d7dfe6",
    "blue": "#1f6feb",
    "green": "#07836b",
    "amber": "#b56b12",
    "red": "#c33b32",
    "violet": "#6654d9",
    "dark": "#111827",
}


def rr(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], fill: str, outline: str | None = None, radius: int = 8) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=1)


def tx(draw: ImageDraw.ImageDraw, xy: tuple[int, int], value: str, color: str = "ink", fnt=F20) -> None:
    draw.text(xy, value, fill=COLORS.get(color, color), font=fnt)


def wrap(value: str, width: int, fnt=F20) -> list[str]:
    avg = max(8, int(fnt.getlength("abcdefghijklmnopqrstuvwxyz") / 26))
    return textwrap.wrap(value, max(14, width // avg))


def bullets(draw: ImageDraw.ImageDraw, items: list[str], x: int, y: int, width: int, line_h: int = 29) -> int:
    for item in items:
        tx(draw, (x, y), "-", "blue", F22)
        for line in wrap(item, width - 34):
            tx(draw, (x + 30, y), line, "ink", F20)
            y += line_h
        y += 8
    return y


def base(title: str, subtitle: str, progress: float) -> Image.Image:
    img = Image.new("RGB", (W, H), COLORS["bg"])
    draw = ImageDraw.Draw(img)
    rr(draw, (24, 20, W - 24, 64), COLORS["panel"], COLORS["line"])
    rr(draw, (42, 32, 62, 52), COLORS["red"], radius=10)
    rr(draw, (72, 32, 92, 52), COLORS["amber"], radius=10)
    rr(draw, (102, 32, 122, 52), COLORS["green"], radius=10)
    rr(draw, (148, 31, W - 44, 54), "#edf2f7")
    tx(draw, (166, 33), "http://localhost:8010", "muted", F16)
    tx(draw, (36, 84), title, "ink", F32)
    tx(draw, (36, 122), subtitle, "muted", F18)
    draw.rectangle((36, H - 24, W - 36, H - 18), fill="#dbe4ee")
    draw.rectangle((36, H - 24, int(36 + (W - 72) * progress), H - 18), fill=COLORS["blue"])
    return img


def sidebar(draw: ImageDraw.ImageDraw, active: str) -> None:
    rr(draw, (36, 156, 252, 644), COLORS["panel"], COLORS["line"])
    rr(draw, (58, 178, 94, 214), COLORS["dark"])
    tx(draw, (65, 184), "IA", "#ffffff", F18)
    tx(draw, (106, 178), "Imperion Suite", "ink", F18)
    tx(draw, (106, 202), "Admin", "muted", F16)
    for idx, item in enumerate(["Overview", "Client Settings", "Workflow Builder", "Leads", "Integrations", "Queue", "Runs", "Audit"]):
        y = 244 + idx * 46
        rr(draw, (56, y, 232, y + 38), COLORS["soft"] if item == active else COLORS["panel"])
        tx(draw, (72, y + 8), item, "ink" if item == active else "muted", F18)


def scene_intro(progress: float) -> Image.Image:
    img = base("Imperion AI Automation Suite", "5-7 minute demo: client workspace to automation and reporting", progress)
    draw = ImageDraw.Draw(img)
    rr(draw, (88, 180, 1192, 590), COLORS["panel"], COLORS["line"])
    tx(draw, (130, 224), "Round 2 Assessment Build", "ink", F42)
    bullets(
        draw,
        [
            "Client workspace support with separate dashboards, webhook keys, settings, and workflows.",
            "Real integration adapters for Gmail, Sheets, Calendar, CRM, WhatsApp, Webhooks, and Slack with sandbox fallbacks.",
            "Workflow builder with trigger, condition, actions, follow-up, queue execution, retries, scheduling, and failure handling.",
            "Observability through analytics, run logs, step logs, trigger history, integration events, audit logs, and rollback snapshots.",
            "Optional Groq workflow generation using llama-3.3-70b-versatile; no paid API is required for the demo.",
        ],
        136,
        304,
        980,
    )
    return img


def scene_setup(progress: float) -> Image.Image:
    img = base("Step 1 - Run From Scratch", "Extract zip, install requirements, seed demo data, and start the server", progress)
    draw = ImageDraw.Draw(img)
    rr(draw, (82, 174, 1198, 594), "#101827")
    commands = [
        "copy .env.example .env",
        "python -m venv .venv",
        ".\\.venv\\Scripts\\activate",
        "pip install -r requirements.txt",
        "python scripts\\seed_demo.py",
        "python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8010",
    ]
    tx(draw, (124, 212), "PowerShell setup", "#93c5fd", F26)
    y = 270
    for command in commands:
        tx(draw, (124, y), f"> {command}", "#e5e7eb", F20)
        y += 45
    tx(draw, (124, 552), "Open http://localhost:8010 and sign in as admin@imperion.local / admin12345", "#86efac", F22)
    return img


def scene_login(progress: float) -> Image.Image:
    img = base("Step 2 - Login and Workspace Isolation", "Default admin account opens the first client workspace", progress)
    draw = ImageDraw.Draw(img)
    rr(draw, (382, 176, 898, 594), COLORS["panel"], COLORS["line"])
    rr(draw, (428, 220, 480, 272), COLORS["dark"])
    tx(draw, (438, 235), "IA", "#ffffff", F20)
    tx(draw, (500, 220), "Imperion AI Automation Suite", "ink", F26)
    tx(draw, (500, 254), "Client automation cockpit", "muted", F18)
    for label, value, y in [("Email", "admin@imperion.local", 330), ("Password", "admin12345", 428)]:
        tx(draw, (428, y), label, "ink", F18)
        rr(draw, (428, y + 28, 852, y + 74), "#ffffff", COLORS["line"])
        tx(draw, (444, y + 40), value, "muted", F18)
    rr(draw, (428, 526, 852, 572), COLORS["blue"])
    tx(draw, (608, 538), "Sign in", "#ffffff", F20)
    return img


def scene_overview(progress: float) -> Image.Image:
    img = base("Step 3 - Analytics Dashboard", "Lead count, workflow runs, conversion, response time, failures, and queue size", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Overview")
    labels = [("Leads", "4"), ("Workflows", "3"), ("Runs", "8"), ("Failures", "0"), ("Queue", "1"), ("AI Tokens", "612")]
    for i, (label, value) in enumerate(labels):
        x = 284 + (i % 3) * 296
        y = 170 + (i // 3) * 116
        rr(draw, (x, y, x + 268, y + 92), COLORS["panel"], COLORS["line"])
        tx(draw, (x + 18, y + 14), label, "muted", F18)
        tx(draw, (x + 18, y + 44), value, "ink", F32)
    rr(draw, (284, 432, 742, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (306, 456), "Lead Status", "ink", F26)
    for idx, (status, color, width) in enumerate([("hot", "red", 260), ("warm", "amber", 180), ("cold", "blue", 96)]):
        y = 510 + idx * 36
        tx(draw, (310, y - 6), status, "ink", F18)
        draw.rectangle((390, y, 690, y + 12), fill=COLORS["soft"])
        draw.rectangle((390, y, 390 + width, y + 12), fill=COLORS[color])
    rr(draw, (770, 432, 1180, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (792, 456), "Integration Health", "ink", F26)
    for idx, item in enumerate(["gmail success - 3 events", "sheets success - 3 events", "crm success - 3 events", "whatsapp success - 3 events"]):
        tx(draw, (796, 508 + idx * 30), item, "muted", F18)
    return img


def scene_settings(progress: float) -> Image.Image:
    img = base("Step 4 - Client Settings", "Each customer has isolated API keys, settings, and integration configuration", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Client Settings")
    rr(draw, (284, 170, 1180, 620), COLORS["panel"], COLORS["line"])
    tx(draw, (310, 200), "Acme Growth Clinic", "ink", F32)
    bullets(
        draw,
        [
            "Workspace API key creates a unique inbound webhook endpoint.",
            "Brand name and notification email personalize workflow actions.",
            "Integration settings can run in sandbox mode or call real SMTP, webhook, CRM, WhatsApp, Calendar, Slack, or Sheets endpoints.",
            "All dashboard data is filtered by workspace, so separate clients do not share leads or automation logs.",
        ],
        314,
        272,
        780,
    )
    rr(draw, (314, 520, 1110, 566), "#eef8f4", COLORS["line"])
    tx(draw, (334, 532), "Webhook: /api/webhooks/{workspace_api_key}/lead", "green", F20)
    return img


def scene_builder(progress: float) -> Image.Image:
    img = base("Step 5 - Workflow Builder", "Build trigger, condition, action chain, and follow-up stages", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Workflow Builder")
    rr(draw, (284, 170, 700, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (310, 200), "Create Workflow", "ink", F26)
    rows = [("Trigger", "Lead Created"), ("Condition", "lead.score >= 45"), ("Actions", "CRM, Sheets, Gmail, WhatsApp"), ("Follow-up", "Calendar task after 1 min")]
    y = 260
    for label, value in rows:
        tx(draw, (314, y), label, "muted", F18)
        rr(draw, (314, y + 26, 664, y + 70), "#ffffff", COLORS["line"])
        tx(draw, (330, y + 38), value, "ink", F18)
        y += 82
    rr(draw, (314, 560, 664, 604), COLORS["blue"])
    tx(draw, (414, 571), "Create Workflow", "#ffffff", F20)
    rr(draw, (728, 170, 1180, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (752, 200), "AI Assisted Builder", "ink", F26)
    tx(draw, (752, 250), "Prompt:", "muted", F18)
    rr(draw, (752, 280, 1148, 434), "#ffffff", COLORS["line"])
    tx(draw, (772, 302), "Create automation for urgent demo leads...", "ink", F18)
    tx(draw, (772, 334), "Sync CRM, Sheets, email, WhatsApp.", "ink", F18)
    tx(draw, (772, 366), "Create human handoff and follow-up.", "ink", F18)
    rr(draw, (752, 464, 1030, 508), COLORS["soft"], COLORS["line"])
    tx(draw, (778, 475), "Generate with Groq or local fallback", "ink", F18)
    return img


def scene_leads(progress: float) -> Image.Image:
    img = base("Step 6 - Lead Capture and Webhook Intake", "Manual entry or external website webhook creates scored leads and triggers workflows", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Leads")
    rr(draw, (284, 170, 1180, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (310, 200), "Lead Capture", "ink", F26)
    rr(draw, (314, 250, 1128, 344), "#eef5ff", COLORS["line"])
    tx(draw, (336, 272), "Manual lead: Riya Sharma, Bright Retail, urgent demo, budget ₹60,000", "ink", F20)
    tx(draw, (336, 306), "Webhook lead: Arjun Mehta from Metro Fitness, urgent demo this week", "ink", F20)
    headers = ["Name", "Contact", "Source", "Status", "Score", "Handoff"]
    xs = [314, 500, 704, 860, 976, 1060]
    for x, header in zip(xs, headers):
        tx(draw, (x, 400), header, "muted", F16)
    draw.line((314, 428, 1128, 428), fill=COLORS["line"], width=2)
    for y, row in [(456, ["Riya Sharma", "riya@example.com", "manual", "hot", "100", "Yes"]), (500, ["Arjun Mehta", "arjun@example.com", "webhook", "hot", "100", "Yes"])]:
        for x, value in zip(xs, row):
            tx(draw, (x, y), value, "red" if value == "hot" else "ink", F18)
    return img


def scene_queue(progress: float) -> Image.Image:
    img = base("Step 7 - Queue, Retries, and Scheduling", "Automation jobs are queued, retried, and delayed follow-ups are scheduled safely", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Queue")
    rr(draw, (284, 170, 1180, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (310, 200), "Queue and Retries", "ink", F26)
    bullets(
        draw,
        [
            "Lead-created trigger queues every matching active workflow.",
            "Each workflow run records status, attempts, duration, error, and step output.",
            "Failures are retried with backoff up to the configured maximum attempts.",
            "Follow-up stage schedules another queued job, so delayed automation is visible and auditable.",
        ],
        314,
        260,
        770,
    )
    rr(draw, (314, 526, 1098, 572), "#fff7e8", COLORS["line"])
    tx(draw, (334, 538), "Example: queued -> running -> completed, or queued -> retrying -> failed", "amber", F20)
    return img


def scene_integrations(progress: float) -> Image.Image:
    img = base("Step 8 - Integration Layer", "Four-plus real service adapters with sandbox outputs for no-paid-API demo", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Integrations")
    providers = [
        ("Gmail", "SMTP or .eml outbox"),
        ("Sheets", "CSV or webhook"),
        ("Calendar", "ICS or webhook"),
        ("CRM", "JSONL or webhook"),
        ("WhatsApp", "Cloud API or sandbox"),
        ("Webhook", "HTTP POST + retries"),
        ("Slack", "Incoming webhook"),
        ("Human Handoff", "task flag on lead"),
    ]
    for idx, (name, desc) in enumerate(providers):
        x = 284 + (idx % 4) * 224
        y = 174 + (idx // 4) * 170
        rr(draw, (x, y, x + 198, y + 126), COLORS["panel"], COLORS["line"])
        tx(draw, (x + 16, y + 22), name, "ink", F22)
        tx(draw, (x + 16, y + 58), desc, "muted", F16)
        rr(draw, (x + 16, y + 88, x + 110, y + 114), "#dff8f2", radius=13)
        tx(draw, (x + 32, y + 91), "success", "green", F16)
    rr(draw, (284, 544, 1180, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (310, 568), "Integration Events: provider, action, request, response, duration, and status are stored for every action.", "ink", F20)
    return img


def scene_runs_audit(progress: float) -> Image.Image:
    img = base("Step 9 - Runs, Audit Logs, and Rollback", "Operational visibility for client stakeholders and engineering review", progress)
    draw = ImageDraw.Draw(img)
    sidebar(draw, "Runs")
    rr(draw, (284, 170, 704, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (310, 200), "Workflow Runs", "ink", F26)
    for idx, item in enumerate(["Lead Intake Omni Sync - completed - 5 steps", "Hot Lead Alert - completed - 3 steps", "Delayed follow-up - queued", "Manual run - completed"]):
        tx(draw, (312, 260 + idx * 44), item, "muted", F18)
    rr(draw, (732, 170, 1180, 622), COLORS["panel"], COLORS["line"])
    tx(draw, (758, 200), "Audit and Rollback", "ink", F26)
    bullets(
        draw,
        [
            "Every settings change, workflow update, queue event, and startup is audited.",
            "Workflow updates save previous versions automatically.",
            "Rollback endpoint restores an older definition safely.",
            "Trigger history shows webhook payloads and matched workflows.",
        ],
        760,
        260,
        360,
    )
    return img


def scene_deploy(progress: float) -> Image.Image:
    img = base("Step 10 - Package and Deploy", "Docker-ready project with README and demo video for submission", progress)
    draw = ImageDraw.Draw(img)
    rr(draw, (90, 178, 1190, 590), COLORS["panel"], COLORS["line"])
    tx(draw, (130, 222), "Deployment Options", "ink", F42)
    bullets(
        draw,
        [
            "Code zip contains source, static dashboard, scripts, Dockerfile, docker-compose, sample webhook payload, and README.",
            "Run locally on http://localhost:8010 or deploy with Docker to Render, Railway, or Fly.io.",
            "Add a persistent /app/data volume so SQLite, outbox files, exports, and calendar drafts survive restarts.",
            "Set GROQ_API_KEY only if you want real AI workflow generation. The platform runs without paid APIs.",
        ],
        136,
        300,
        980,
    )
    rr(draw, (136, 526, 1138, 570), "#edf7f3", COLORS["line"])
    tx(draw, (158, 536), "End-to-end: lead capture -> workflow queue -> integrations -> analytics -> audit -> deployment.", "green", F22)
    return img


SCENES = [
    (scene_intro, 32),
    (scene_setup, 38),
    (scene_login, 28),
    (scene_overview, 34),
    (scene_settings, 32),
    (scene_builder, 42),
    (scene_leads, 34),
    (scene_queue, 32),
    (scene_integrations, 34),
    (scene_runs_audit, 34),
    (scene_deploy, 30),
]


def cursor(draw: ImageDraw.ImageDraw, frame: int, total: int) -> None:
    t = frame / max(1, total - 1)
    x = int(1030 + 96 * math.sin(t * math.pi * 2))
    y = int(210 + 340 * t)
    points = [(x, y), (x + 22, y + 52), (x + 34, y + 34), (x + 58, y + 58), (x + 70, y + 46), (x + 46, y + 22)]
    draw.polygon(points, fill="#111827")
    draw.line(points + [points[0]], fill="#ffffff", width=2)


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    if OUT_FILE.exists():
        OUT_FILE.unlink()
    writer = cv2.VideoWriter(str(OUT_FILE), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    if not writer.isOpened():
        raise RuntimeError("Could not open video writer")

    total_duration = sum(duration for _, duration in SCENES)
    elapsed = 0
    for renderer, duration in SCENES:
        frames = duration * FPS
        for frame in range(frames):
            progress = (elapsed + frame / FPS) / total_duration
            image = renderer(progress)
            cursor(ImageDraw.Draw(image), frame, frames)
            writer.write(cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR))
        elapsed += duration
    writer.release()
    print(OUT_FILE)


if __name__ == "__main__":
    main()

