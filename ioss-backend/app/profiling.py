import logging
import os

logger = logging.getLogger(__name__)


def setup_profiling(service_name: str = "ioss-backend"):
    server_address = os.getenv("PYROSCOPE_SERVER_ADDRESS")
    if not server_address:
        logger.info("PYROSCOPE_SERVER_ADDRESS not set, profiling disabled for %s.", service_name)
        return

    try:
        import pyroscope
    except ImportError:
        logger.warning(
            "pyroscope package is not installed, profiling disabled for %s.", service_name
        )
        return

    application_name = os.getenv("PYROSCOPE_APPLICATION_NAME", service_name)
    tags = {
        "namespace": os.getenv("PYROSCOPE_NAMESPACE", ""),
        "pod": os.getenv("PYROSCOPE_POD_NAME", ""),
        "container": os.getenv("PYROSCOPE_CONTAINER_NAME", ""),
    }
    tags = {key: value for key, value in tags.items() if value}

    pyroscope.configure(
        application_name=application_name,
        server_address=server_address,
        tags=tags,
    )

    logger.info("Profiling enabled for %s exporting to %s", service_name, server_address)
