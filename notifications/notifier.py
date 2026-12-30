import os
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

import config
from logic.trends import period_of_hour

load_dotenv(config.BASE_DIR / ".env")

SEMAPHORE_URL = "https://api.semaphore.co/api/v4/messages"
PUSH_TITLE = "Bangus mortality alert"


def send_sms(message, dry_run=False):
    """Send one SMS through Semaphore. Returns True only if really sent."""
    api_key = os.getenv("SEMAPHORE_API_KEY", "").strip()
    numbers = [n.strip() for n in os.getenv("SMS_RECIPIENTS", "").split(",") if n.strip()]

    if dry_run or not api_key or not numbers:
        print(f"[SMS dry-run] ({len(message)} chars) {message}")
        return False

    data = {"apikey": api_key, "number": ",".join(numbers), "message": message}
    sender = os.getenv("SMS_SENDER_NAME", "").strip()
    if sender:
        data["sendername"] = sender

    response = requests.post(SEMAPHORE_URL, data=data, timeout=15)
    response.raise_for_status()
    print(f"[SMS sent] to {len(numbers)} recipient(s)")
    return True


def send_push(title, message, dry_run=False):
    """Send one push notification through ntfy. Returns True only if really sent."""
    server = os.getenv("NTFY_SERVER", "https://ntfy.sh").strip().rstrip("/")
    topic = os.getenv("NTFY_TOPIC", "").strip()

    if dry_run or not topic:
        print(f"[PUSH dry-run] {title}: {message}")
        return False

    response = requests.post(
        f"{server}/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": title, "Priority": "high", "Tags": "warning"},
        timeout=15,
    )
    response.raise_for_status()
    print("[PUSH sent]")
    return True


class MortalityNotifier:
    """Collects confirmed deaths and sends ONE combined SMS + push per batch.

    Usage in the detection loop:
        notifier.add(when)   # each time a fish is confirmed dead
        notifier.poll()      # every frame; sends when the batch window ends
        notifier.flush()     # once at shutdown, to send anything left over
    """

    def __init__(self, db=None, batch_seconds=None, sms=None, push=None, dry_run=False):
        self.db = db
        self.batch_seconds = (
            config.NOTIFY_BATCH_SECONDS if batch_seconds is None else batch_seconds
        )
        self.sms = config.NOTIFY_SMS if sms is None else sms
        self.push = config.NOTIFY_PUSH if push is None else push
        self.dry_run = dry_run

        self.pending = []          # datetimes of deaths waiting to be reported
        self.first_added = None    # wall-clock time the current batch started
        self.last_message = None   # the last message built (handy for tests)

    def add(self, when):
        if not self.pending:
            self.first_added = time.time()
        self.pending.append(when)

    def poll(self):
        """Send the batch if its time window has passed."""
        if self.pending and time.time() - self.first_added >= self.batch_seconds:
            self.flush()

    def build_message(self):
        count = len(self.pending)
        first = min(self.pending)
        text = (
            f"BANGUS ALERT: {count} bangus died "
            f"({period_of_hour(first.hour)}, {first.strftime('%H:%M')})."
        )
        if self.db is not None:
            today = datetime.now().strftime("%Y-%m-%d")
            text += f" Total today: {self.db.count_events(since=today)}."
        return text

    def flush(self):
        """Send everything waiting as one message."""
        if not self.pending:
            return

        message = self.build_message()
        self.last_message = message
        self.pending = []
        self.first_added = None

        # A notification problem must never stop the detector.
        if self.sms:
            try:
                send_sms(message, dry_run=self.dry_run)
            except Exception as error:
                print(f"[SMS FAILED] {error}")

        if self.push:
            try:
                send_push(PUSH_TITLE, message, dry_run=self.dry_run)
            except Exception as error:
                print(f"[PUSH FAILED] {error}")