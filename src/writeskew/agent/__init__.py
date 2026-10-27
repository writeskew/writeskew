"""The in-app hook. Runs INSIDE the app container, not in the writeskew process.

Rules: standard library + the app's own SQLAlchemy only. Never import from writeskew.*
outside this package, because the app container does not have writeskew's dependencies.
Owner: lane A (hook code). Lane B mounts it into the container (task S1-B-03).
"""
