import logging
import time
from threading import Thread

from ..models import Striker

logger = logging.getLogger(__name__)


def init_schedule():
    """Check all strikers at the beginning of every minute."""

    def loop():
        while True:
            # Slightly late, as waking up too early would check the old minute
            time.sleep(60 - time.time() % 60 + 0.05)
            try:
                Striker.run_checks()
            except Exception:
                # Otherwise the thread would die and no bell would ring again
                logger.exception("The strikers could not be checked")

    Thread(target=loop, daemon=True).start()
