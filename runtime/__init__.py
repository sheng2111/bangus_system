"""Live monitoring runtime for the Bangus Mortality Monitor.

The worker in `runtime.worker` runs the capture -> YOLO -> tracking ->
temporal analysis loop and publishes what it sees so the dashboard can show
it. The dashboard and the worker are separate processes that never import
each other's code; they only share the database and the live state folder.
"""
