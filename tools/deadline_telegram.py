"""Moseng's Hassan on Telegram: a bot that tells how the Deadline jobs are
going (frames left and the estimated time) when asked, every few minutes
while something renders, and as soon as a job finishes or fails.

    python tools/deadline_telegram.py --setup    store the bot token (from @BotFather)
    python tools/deadline_telegram.py            run the bot
    python tools/deadline_telegram.py --print    the summary here, without Telegram

In Telegram:

    /start        the first chat that sends it gets the bot's messages
    /status       the summary now
    /every <min>  a summary every <min> minutes while jobs render (0: off)

The token and the chats live in ~/.moseng_hassan/telegram.json, outside the
repository (HASSAN_TELEGRAM_TOKEN overrides the token). Chats other than the
first are ignored until added to "chats" there. Moseng's Backpack can run
the same bot in the background (its Settings → Deadline, same file); while
it does ("backpack": true), this script refuses to start a second one. Standard library only; it
asks Deadline through deadlinecommand (DEADLINE_PATH), so it runs on any
machine with the Deadline Client.
"""

import argparse
import datetime
import getpass
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

CONFIG = os.path.join(os.path.expanduser("~"), ".moseng_hassan", "telegram.json")
DEFAULTS = {"token": "", "chats": [], "every_minutes": 30}
API = "https://api.telegram.org"
POLL = 30.0                       # seconds between looks at Deadline's job list
WATCHED = ("Active", "Pending")   # job statuses the summary shows
DEADLINE_ERRORS = (OSError, RuntimeError, subprocess.SubprocessError)


def log(text: str) -> None:
    print(time.strftime("%H:%M:%S ") + text, flush=True)


# ── Settings ──────────────────────────────────────────────────────────────────

def load_config(path: str = CONFIG) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    # Keys this script doesn't use (Backpack's "backpack") are kept as they are.
    return {**DEFAULTS, "chats": [], **(saved if isinstance(saved, dict) else {})}


def save_config(cfg: dict, path: str = CONFIG) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# ── Deadline ──────────────────────────────────────────────────────────────────

def deadline_command() -> str:
    exe = "deadlinecommand.exe" if os.name == "nt" else "deadlinecommand"
    root = os.environ.get("DEADLINE_PATH", "")
    if root and os.path.isfile(os.path.join(root, exe)):
        return os.path.join(root, exe)
    found = shutil.which("deadlinecommand")
    if not found:
        raise RuntimeError("deadlinecommand not found: install the Deadline Client (DEADLINE_PATH)")
    return found


def call(*args: str, timeout: float = 120) -> str:
    flags = 0x08000000 if os.name == "nt" else 0          # CREATE_NO_WINDOW
    done = subprocess.run([deadline_command(), *args], capture_output=True, text=True, timeout=timeout,
                          creationflags=flags, encoding="utf-8", errors="replace")
    return done.stdout


def records(text: str) -> list:
    """deadlinecommand's key=value lines as dicts; a key seen twice starts
    the next record."""
    out, cur = [], {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key or " " in key:
            continue
        if key in cur:
            out.append(cur)
            cur = {}
        cur[key] = value.strip()
    if cur:
        out.append(cur)
    return out


def jobs(statuses=WATCHED) -> list:
    """The jobs whose status is one of `statuses`."""
    found = []
    for status in statuses:
        found += [j for j in records(call("-GetJobsFilter", "Status=" + status)) if j.get("ID")]
    return found


def job(ids: list) -> dict:
    """{ID: job} of the jobs Deadline still has."""
    if not ids:
        return {}
    return {j["ID"]: j for j in records(call("-GetJob", ",".join(ids), "false")) if j.get("ID") in ids}


def tasks(job_id: str) -> list:
    return [t for t in records(call("-GetJobTasks", job_id)) if "TaskId" in t or "TaskID" in t]


def count_frames(text: str) -> int:
    """'1001-1010', '1,2,3', '1-20x2' … → how many frames."""
    n = 0
    for part in re.split(r"[,\s]+", text.strip()):
        m = re.fullmatch(r"(-?\d+)(?:-(-?\d+)(?:[x:](\d+))?)?", part)
        if not m:
            continue
        if m.group(2) is None:
            n += 1
        else:
            a, b, step = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
            n += abs(b - a) // max(step, 1) + 1
    return n


def seconds(span: str) -> float:
    """.NET TimeSpan text ([d.]hh:mm:ss[.fffffff]) → seconds."""
    m = re.fullmatch(r"(?:(\d+)\.)?(\d+):(\d+):(\d+)(?:\.(\d+))?", span.strip())
    if not m:
        return 0.0
    d, h, mi, s, frac = m.groups()
    return int(d or 0) * 86400 + int(h) * 3600 + int(mi) * 60 + int(s) + float("0." + (frac or "0"))


def moment(text: str):
    """Deadline's 'Dec 08/26  19:51:45' (local time) → datetime, or None."""
    try:
        return datetime.datetime.strptime(" ".join(text.split()), "%b %d/%y %H:%M:%S")
    except ValueError:
        return None


def progress(task_list: list, now: datetime.datetime) -> dict:
    """Frames left and the estimated time of a job, from its tasks.

    A task takes the average of the finished ones (before the first one
    finishes: what the rendering ones' progress suggests); the work left is
    the queued tasks plus the rest of the rendering ones, shared by the
    Workers rendering now."""
    frames = left = failed = queued = 0
    took, rendering, workers = [], [], set()
    for t in task_list:
        n = count_frames(t.get("TaskFrameList") or t.get("FrameString") or "") or 1
        frames += n
        status = t.get("Status", "")
        if status == "Completed":
            took.append(seconds(t.get("RenderTime", "")))
            continue
        left += n
        if status == "Rendering":
            start = moment(t.get("RenderStartTime", ""))
            elapsed = max((now - start).total_seconds(), 0.0) if start else 0.0
            pct = re.match(r"\s*(\d+(?:\.\d+)?)", t.get("Progress", ""))
            rendering.append((elapsed, float(pct.group(1)) / 100 if pct else 0.0))
            workers.add(t.get("SlaveName") or str(len(workers)))
        elif status in ("Queued", "Pending"):
            queued += 1
        elif status == "Failed":
            failed += 1
    average = sum(took) / len(took) if took else None
    if average is None:
        guesses = [elapsed / p for elapsed, p in rendering if p > 0.02]
        average = sum(guesses) / len(guesses) if guesses else None
    eta = None
    if average is not None:
        work = queued * average
        for elapsed, p in rendering:
            work += elapsed * (1 - p) / p if p > 0.02 else max(average - elapsed, 0.0)
        eta = work / max(len(workers), 1)
    return {"frames": frames, "left": left, "rendering": len(rendering), "workers": len(workers),
            "failed": failed, "average": average, "eta": eta}


# ── Messages ──────────────────────────────────────────────────────────────────

def duration(s: float) -> str:
    s = int(round(s))
    if s < 60:
        return "%d초" % s
    h, m = divmod(s // 60, 60)
    return "%d시간 %d분" % (h, m) if h else "%d분" % m


def bar(fraction: float, width: int = 10) -> str:
    full = int(round(max(0.0, min(1.0, fraction)) * width))
    return "▓" * full + "░" * (width - full)


def _name(j: dict) -> str:
    return html.escape(j.get("Name") or j.get("ID", "?"))


def report(now: datetime.datetime = None) -> tuple:
    """(message, rendering): every active / pending job by batch, with its
    frames left and estimate; whether any task renders now."""
    now = now or datetime.datetime.now()
    found = jobs()
    if not found:
        return "🟢 <b>Deadline</b>: 진행 중인 잡이 없습니다.", False
    batches = {}
    for j in found:
        batches.setdefault(j.get("BatchName") or "", []).append(j)
    busy = 0
    lines = []
    for batch, members in sorted(batches.items()):
        if batch:
            lines.append("\n📦 <b>%s</b>" % html.escape(batch))
        for j in sorted(members, key=lambda j: j.get("SubmitDateTime", "")):
            if j.get("Status") == "Pending":
                lines.append("⏸ %s: 다른 잡을 기다리는 중" % _name(j))
                continue
            p = progress(tasks(j["ID"]), now)
            busy += p["rendering"] > 0
            done = (p["frames"] - p["left"]) / p["frames"] if p["frames"] else 0.0
            lines.append("🎬 %s  %s %d%%" % (_name(j), bar(done), round(done * 100)))
            info = "   남은 프레임 %d / %d" % (p["left"], p["frames"])
            if p["rendering"]:
                info += " · 렌더 중 %d (Worker %d대)" % (p["rendering"], p["workers"])
            if p["failed"]:
                info += " · 실패 태스크 %d" % p["failed"]
            lines.append(info)
            if p["eta"] is None:
                lines.append("   예상 시간: 첫 태스크가 끝나면 계산됩니다")
            elif p["rendering"]:
                end = now + datetime.timedelta(seconds=p["eta"])
                lines.append("   예상 남은 시간 %s (%s 완료 예상)" % (duration(p["eta"]), end.strftime("%H:%M")))
            else:
                lines.append("   남은 작업 약 %s (Worker 1대 기준, 렌더 대기 중)" % duration(p["eta"]))
    head = "🎬 <b>Deadline</b>: 잡 %d개 (렌더 중 %d)" % (len(found), busy)
    return head + "\n" + "\n".join(lines).lstrip("\n"), busy > 0


def summary() -> str:
    return report()[0]


def finished(ids: list) -> list:
    """Messages for jobs that left the watched statuses: completed or failed
    (deleted and suspended ones say nothing)."""
    out = []
    for j in job(ids).values():
        status = j.get("Status", "")
        batch = j.get("BatchName") or ""
        where = " (%s)" % html.escape(batch) if batch else ""
        if status == "Completed":
            start, end = moment(j.get("StartedDateTime", "")), moment(j.get("CompletedDateTime", ""))
            took = " · %s 걸림" % duration((end - start).total_seconds()) if start and end else ""
            out.append("✅ 완료: <b>%s</b>%s%s" % (_name(j), where, took))
        elif status == "Failed":
            out.append("❌ 실패: <b>%s</b>%s\nDeadline Monitor에서 오류 보고서를 확인하세요." % (_name(j), where))
    return out


# ── Telegram ──────────────────────────────────────────────────────────────────

class Telegram:
    def __init__(self, token: str, api: str = API):
        self.url = "%s/bot%s/" % (api.rstrip("/"), token)

    def call(self, method: str, params: dict = None, wait: float = 30):
        data = json.dumps(params or {}).encode("utf-8")
        req = urllib.request.Request(self.url + method, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=wait) as r:
            reply = json.loads(r.read().decode("utf-8"))
        if not reply.get("ok"):
            raise RuntimeError("Telegram %s: %s" % (method, reply.get("description")))
        return reply.get("result")

    def updates(self, offset: int, wait: float) -> list:
        """New messages, waiting up to `wait` seconds for one (long polling)."""
        return self.call("getUpdates", {"offset": offset, "timeout": int(wait)}, wait=wait + 15)

    def send(self, chat: int, text: str) -> None:
        self.call("sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML",
                                  "disable_web_page_preview": True})


HELP = ("Moseng's Hassan: Deadline 알림\n"
        "/status  지금 잡 상황 (남은 프레임, 예상 시간)\n"
        "/every 분  렌더 중일 때 그 간격으로 요약 (0이면 끔)\n"
        "완료되거나 실패한 잡은 바로 알려 드립니다.")


class Bot:
    def __init__(self, cfg: dict, tg: Telegram, path: str = CONFIG):
        self.cfg, self.tg, self.path = cfg, tg, path
        self.offset = 0
        self.seen = set()               # IDs of the watched jobs at the last look
        self.next_look = 0.0
        self.next_summary = time.time() + self.every()

    def every(self) -> float:
        return max(0.0, float(self.cfg.get("every_minutes") or 0)) * 60

    def send(self, chat: int, text: str) -> None:
        try:
            self.tg.send(chat, text)
        except (OSError, RuntimeError, ValueError) as exc:
            log("could not send to %s: %s" % (chat, exc))

    def broadcast(self, text: str) -> None:
        for chat in self.cfg["chats"]:
            self.send(chat, text)

    def safe_report(self) -> tuple:
        try:
            return report()
        except DEADLINE_ERRORS as exc:
            return "⚠️ Deadline에 물어보지 못했습니다: %s" % html.escape(str(exc)), False

    def handle(self, update: dict) -> None:
        msg = update.get("message") or {}
        chat = (msg.get("chat") or {}).get("id")
        text = (msg.get("text") or "").strip()
        if chat is None or not text.startswith("/"):
            return
        command, _, arg = text.partition(" ")
        command = command.split("@")[0].lower()
        if chat not in self.cfg["chats"]:
            if command == "/start" and not self.cfg["chats"]:
                self.cfg["chats"].append(chat)
                save_config(self.cfg, self.path)
                log("chat %s registered" % chat)
                self.send(chat, "이 채팅을 등록했습니다.\n" + HELP)
            else:
                log("ignored chat %s (not in %s)" % (chat, self.path))
            return
        if command == "/status":
            self.send(chat, self.safe_report()[0])
        elif command == "/every":
            try:
                minutes = max(0, int(arg.strip()))
            except ValueError:
                self.send(chat, "예: /every 30  (0이면 끔)")
                return
            self.cfg["every_minutes"] = minutes
            save_config(self.cfg, self.path)
            self.next_summary = time.time() + self.every()
            self.send(chat, "렌더 중일 때 %d분마다 요약합니다." % minutes if minutes else "주기 요약을 껐습니다.")
        else:
            self.send(chat, HELP)

    def look(self) -> None:
        """Tell about the jobs that finished or failed since the last look;
        the periodic summary while something renders."""
        try:
            now = {j["ID"] for j in jobs()}
            gone = finished(sorted(self.seen - now))
        except DEADLINE_ERRORS as exc:
            log("Deadline: %s" % exc)
            return
        self.seen = now
        for text in gone:
            self.broadcast(text)
        if self.every() and now and time.time() >= self.next_summary:
            self.next_summary = time.time() + self.every()
            text, rendering = self.safe_report()
            if rendering:
                self.broadcast(text)

    def step(self) -> None:
        if time.time() >= self.next_look:
            self.next_look = time.time() + POLL
            self.look()
        wait = min(25.0, max(1.0, self.next_look - time.time()))
        try:
            for update in self.tg.updates(self.offset, wait):
                self.offset = max(self.offset, update["update_id"] + 1)
                self.handle(update)
        except (OSError, RuntimeError, ValueError) as exc:
            log("Telegram: %s" % exc)
            time.sleep(5)

    def run(self) -> None:
        log("watching Deadline; chats: %s" % (self.cfg["chats"] or "none yet, send /start to the bot"))
        try:
            self.seen = {j["ID"] for j in jobs()}
        except DEADLINE_ERRORS as exc:
            log("Deadline: %s" % exc)
        self.next_look = time.time() + POLL
        while True:
            self.step()


def setup(path: str, api: str) -> int:
    token = getpass.getpass("Bot token from @BotFather (not shown): ").strip()
    if not re.fullmatch(r"\d+:[\w-]{20,}", token):
        print("That does not look like a bot token (123456:ABC...).")
        return 1
    try:
        me = Telegram(token, api).call("getMe", wait=20)
    except (OSError, RuntimeError, ValueError) as exc:
        print("Telegram did not accept it: %s" % exc)
        return 1
    cfg = load_config(path)
    cfg["token"] = token
    save_config(cfg, path)
    print("Saved for @%s in %s.\nRun the bot, then send /start to @%s in Telegram."
          % (me.get("username"), path, me.get("username")))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--print", dest="show", action="store_true", help="print the summary and quit")
    ap.add_argument("--setup", action="store_true", help="store the bot token")
    ap.add_argument("--config", default=CONFIG, help=argparse.SUPPRESS)
    ap.add_argument("--api", default=API, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.show:
        print(html.unescape(re.sub(r"</?b>", "", summary())))
        return 0
    if args.setup:
        return setup(args.config, args.api)
    cfg = load_config(args.config)
    if cfg.get("backpack"):
        print("Moseng's Backpack runs this bot (its Settings, Deadline page). Turn it off there to run it here.")
        return 1
    token = os.environ.get("HASSAN_TELEGRAM_TOKEN") or cfg["token"]
    if not token:
        print("No bot token yet: python %s --setup" % sys.argv[0])
        return 1
    try:
        Bot(cfg, Telegram(token, args.api), args.config).run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
