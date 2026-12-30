"""Start and stop the live worker from the dashboard.

The dashboard runs in its own process, so it starts the worker as a child
process and keeps the pid in a file. The worker talks back through the
database and the live state folder.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

import config
from runtime.state import LiveState


class LiveController:
    """Manages the live worker process."""

    def __init__(self, state_dir=None):
        self.state_dir = Path(state_dir or (config.OUTPUTS_DIR / "live"))
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.pid_file = self.state_dir / "worker.pid"
        self.log_file = self.state_dir / "worker.log"
        self.state = LiveState(self.state_dir)

    # ------------------------------------------------------------------

    def _read_pid(self):
        try:
            return int(self.pid_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    def _process(self, pid):
        """The worker process, when it is really our worker."""
        if pid is None:
            return None
        try:
            process = psutil.Process(pid)
            cmdline = " ".join(process.cmdline())
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return None
        if "runtime.worker" not in cmdline:
            return None  # the pid was taken by something else
        return process

    def is_running(self):
        return self._process(self._read_pid()) is not None

    def status(self):
        """Everything the dashboard needs to show about the live worker."""
        state = self.state.read() or {}
        running = self.is_running()
        if not running and state:
            state = dict(state)
            if state.get("status") in ("processing", "connecting", "reconnecting"):
                state["status"] = "stopped"
                state["message"] = "The monitoring worker is not running"
        return {
            "running": running,
            "pid": self._read_pid(),
            "state": state,
            "log_file": str(self.log_file),
        }

    # ------------------------------------------------------------------

    def start(self, source, camera_name="Camera 1", db_path=None,
              notify="live", port=None, overrides=None):
        """Start the worker. Returns (started, message)."""
        if self.is_running():
            return False, "The worker is already running."

        cmd = [
            sys.executable, "-m", "runtime.worker",
            "--source", str(source),
            "--camera", str(camera_name),
            "--notify", notify,
            "--state-dir", str(self.state_dir),
        ]
        if db_path:
            cmd += ["--db", str(db_path)]
        if port:
            cmd += ["--port", str(port)]

        for key, value in (overrides or {}).items():
            if key in ("conf", "dead_after", "motion_px"):
                cmd += [f"--{key.replace('_', '-')}", str(value)]

        env = dict(os.environ)
        env["PYTHONPATH"] = str(config.BASE_DIR) + os.pathsep + env.get("PYTHONPATH", "")

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with open(self.log_file, "a", encoding="utf-8") as log:
            log.write(f"\n--- started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            log.flush()
            process = subprocess.Popen(
                cmd,
                cwd=str(config.BASE_DIR),
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                creationflags=creationflags,
            )

        self.pid_file.write_text(str(process.pid), encoding="utf-8")

        # Give it a moment so a broken command is reported right away.
        time.sleep(1.5)
        if process.poll() is not None:
            return False, (
                f"The worker stopped immediately. Check {self.log_file.name} "
                f"in the live folder for the reason."
            )
        return True, f"Monitoring started for {camera_name}."

    def stop(self, db_path=None):
        """Stop the worker. Returns (stopped, message).

        Windows does not let a process handle a termination signal, so the
        controller records the stop itself instead of relying on the worker.
        """
        process = self._process(self._read_pid())
        if process is None:
            self.pid_file.unlink(missing_ok=True)
            return False, "The worker was not running."

        try:
            process.terminate()
            process.wait(timeout=8)
        except psutil.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=5)
            except psutil.TimeoutExpired:
                pass
        except psutil.NoSuchProcess:
            pass

        self.pid_file.unlink(missing_ok=True)
        self._mark_stopped(db_path)
        return True, "Monitoring stopped."

    def _mark_stopped(self, db_path=None):
        """Leave the state and the log showing that the worker is gone."""
        state = self.state.read()
        if state:
            state["status"] = "stopped"
            state["message"] = "The monitoring worker was stopped"
            state.setdefault("stages", {})["camera"] = {
                "status": "disconnected", "message": "The worker was stopped",
            }
            state["stages"]["frames"] = {
                "status": "idle", "message": "No frames are arriving",
            }
            self.state.publish(state)

        if db_path:
            try:
                from db.database import Database

                Database(db_path).add_log(
                    "Live monitoring stopped by the operator",
                    "info", "session",
                )
            except Exception:
                pass

    def restart(self, source, camera_name="Camera 1", db_path=None,
                notify="live", port=None, overrides=None):
        self.stop(db_path)
        time.sleep(0.5)
        return self.start(source, camera_name, db_path, notify, port, overrides)
