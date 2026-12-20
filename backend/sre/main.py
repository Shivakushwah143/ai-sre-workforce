import logging
from .api import create_app
logging.getLogger("sre.api").setLevel(logging.INFO)
logging.getLogger("sre.api").addHandler(logging.StreamHandler())
from .otel import initialize
initialize()
app=create_app()
