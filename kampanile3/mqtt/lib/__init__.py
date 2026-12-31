import logging
import time
from threading import Thread

from django.conf import settings
from ha_mqtt_discoverable import DeviceInfo, Settings

from .jukebox import Jukebox
from .module import Module
from .state_sensors import StateSensors

logger = logging.getLogger(__name__)

# Seconds to wait before trying to reach the broker again
RETRY_INTERVAL = 30


def init_mqtt():
    mqtt_settings = Settings.MQTT(
        host=settings.MQTT_HOST,
        port=settings.MQTT_PORT,
        username=settings.MQTT_USERNAME,
        password=settings.MQTT_PASSWORD,
    )

    device_info = DeviceInfo(
        name=settings.MQTT_DEVICE_NAME,
        identifiers=settings.MQTT_DEVICE_IDENTIFIERS,
    )

    # Binary sensor to show whether the carillon is currently playing
    StateSensors(device_info, mqtt_settings)

    # Jukebox funcationality to play songs selected via MQTT
    Jukebox(device_info, mqtt_settings)

    # Connect to GPIO inputs as triggers if GPIO is enabled
    if settings.GPIO:
        from .gpio import GPIO

        GPIO(device_info, mqtt_settings)


def init_mqtt_thread():
    """Connect in the background and retry until the broker is reachable."""

    def connect():
        while True:
            try:
                init_mqtt()
                return
            except OSError as e:
                logger.warning(
                    "MQTT broker not reachable, retrying in %s s: %s",
                    RETRY_INTERVAL,
                    e,
                )
                time.sleep(RETRY_INTERVAL)

    Thread(target=connect, daemon=True).start()


__all__ = [
    "Jukebox",
    "Module",
    "StateSensors",
    "init_mqtt",
    "init_mqtt_thread",
]
