# Bangus Mortality Monitor

Automated bangus mortality detection and counting using YOLO with temporal
mortality data analysis.

CCTV frames go into a YOLO detector with ByteTrack tracking. A fish that
stays still long enough is flagged as a mortality event, counted once, and
saved with its photo. The dashboard shows the live feed, the events, the
statistics and the reports.

> **No bangus model has been trained yet.** The project ships with the
> placeholder YOLO11n weights, so the workflow can be proven from camera to
> report. No detection accuracy can be claimed until a model is trained on
> bangus footage.

## How it fits together

```
CCTV / RTSP camera
        |
        v
runtime/worker.py        capture -> YOLO -> ByteTrack -> temporal rules
        |                              |
        |                              +--> events + photos --> SQLite
        +--> live state (status + annotated frames) --> local video server
        |
        v
dashboard/app.py         Streamlit, reads the database and the live state
```

The worker and the dashboard are separate processes. They only share the
SQLite database and the folder `outputs/live/`.

| Folder | What is in it |
| --- | --- |
| `capture/` | Reading frames from a file, a webcam or an RTSP URL |
| `detection/` | YOLO detection, tracking and the drawing of the overlays |
| `logic/` | The temporal mortality rules and the statistics |
| `db/` | The database schema and every SQL statement in the project |
| `runtime/` | The live worker, the live state and the local video server |
| `dashboard/` | The Streamlit pages |
| `reports/` | The PDF and Excel report generators |
| `notifications/` | SMS (Semaphore) and push (ntfy) alerts |
| `outputs/` | The database, the snapshots and the live state |

## Setup

```bash
python -m venv venv
venv/Scripts/pip install -r requirements.txt        # Windows
# venv/bin/pip install -r requirements.txt           # macOS / Linux
```

Copy `.env` and fill in the SMS key and the push topic. Secrets are only
read from `.env`, never from the code.

## Running it

**1. The dashboard**

```bash
venv/Scripts/streamlit run dashboard/app.py
```

Open the address it prints. The dashboard has seven sections: Dashboard,
Live Monitoring, Event History, Analytics, Reports, System Logs and Settings.

**2. Live monitoring**

Either press **Start monitoring** on the Live Monitoring page, or run the
worker by hand:

```bash
venv/Scripts/python -m runtime.worker --source rtsp://user:pass@192.168.1.10:554/stream1 --camera "Cage 1"
```

The worker publishes the annotated video on
`http://127.0.0.1:8765/stream.mjpg` and its status in `outputs/live/`.
It reconnects on its own when the camera drops, and it writes every camera
change and every error to the system logs.

**3. A single recorded video**

```bash
venv/Scripts/python main.py --source data/sample.mp4
```

## The numbers the system keeps apart

| Number | Where it comes from |
| --- | --- |
| Fish detected | The detections in the current frame |
| Fish tracked | The identities the tracker is following right now |
| Mortality events | Unique events the temporal rules confirmed |

A fish is counted once. The same fish in ten consecutive frames is still one
event.

## The temporal rules

A tracked fish counts as dead when its centre stays within
`MOTION_THRESHOLD_PX` pixels of an anchor point for `DEAD_AFTER_SECONDS`
seconds. The values live in `config.py` and can be changed in Settings while
the worker is running.

The time of day buckets are morning (05:00-11:59), afternoon (12:00-17:59),
evening (18:00-23:59) and night (00:00-04:59).

## Reviewing the events

Every event starts as *awaiting review*. A reviewer can confirm it, dismiss
it as a false detection or leave a note. The detection record itself is
never changed and every review is kept in an audit trail.

## Reports

The Reports page builds a PDF (summary, charts, event table and detection
photos) and an Excel file with four sheets. Rows that came from the demo
seeder are marked as synthetic and the report says so, so they can never be
mistaken for research results.

## Tests

```bash
venv/Scripts/python run_tests.py
```

This runs the database, trends, analytics, review, runtime, report, mortality
simulation, notification and video checks. `test_detection.py` and
`test_tracking.py` need a video window, so run them by hand.

To fill a demo database for the pages:

```bash
venv/Scripts/python seed_demo_events.py
```

## What is not measured here

The system watches the cages with cameras. It does not measure dissolved
oxygen, pH, temperature, conductivity, TDS or salinity. Those readings have
to come from real sensors, which would be a separate module with its own
data source.
