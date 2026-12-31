import logging
import time
from abc import ABC, abstractmethod

from django.conf import settings
from ha_mqtt_discoverable import DeviceInfo, Discoverable, EntityInfo, Settings

logger = logging.getLogger(__name__)

# Seconds to wait for the broker to accept a connection
CONNECT_TIMEOUT = 5


class Module(ABC):
    def __init__(self, device_info: DeviceInfo, mqtt_settings: Settings.MQTT):
        self.device = device_info
        self.mqtt_settings = mqtt_settings
        self.init_sensors()

    @abstractmethod
    def init_sensors(self):
        pass

    @staticmethod
    def unique_id(name: str) -> str:
        """Prefix the name, as IDs have to be unique across all MQTT devices."""
        return f"{settings.MQTT_DEVICE_IDENTIFIERS}_{name}"

    def settings_for(self, info: EntityInfo) -> Settings:
        """
        Settings for an entity that becomes unavailable in Home Assistant if the
        connection is lost. Pass the created entity to `announce` afterwards.
        """
        return Settings(mqtt=self.mqtt_settings, entity=info, manual_availability=True)

    @staticmethod
    def announce(entity: Discoverable) -> None:
        """
        Publish the entity and mark it as available. Has to be called before
        anything else is published, as messages may get lost until the broker
        has accepted the connection.
        """
        client = entity.mqtt_client
        # Otherwise an error while handling a message, e.g. a missing MIDI port,
        # would end the connection of this entity for good.
        client.suppress_exceptions = True
        client.enable_logger()
        library_on_connect = client.on_connect

        def publish():
            entity.write_config()
            # The broker publishes the last will if the connection is lost, so
            # this has to be repeated after each reconnect.
            entity.set_availability(True)
            if entity.retain and entity.last_state is not None:
                entity._update_state(entity.last_state, force_update=True)

        def on_connect(client, userdata, flags, reason_code, properties):
            if reason_code.is_failure:
                # E.g. a wrong password, the client keeps trying to connect
                logger.error("MQTT broker refused the connection: %s", reason_code)
                return
            if library_on_connect:
                library_on_connect(client, userdata, flags, reason_code, properties)
            publish()

        client.on_connect = on_connect

        deadline = time.monotonic() + CONNECT_TIMEOUT
        while not client.is_connected() and time.monotonic() < deadline:
            time.sleep(0.01)
        publish()

    @staticmethod
    def remove(entity: Discoverable) -> None:
        """Remove the entity from Home Assistant and close its connection."""
        entity.delete()
        entity.mqtt_client.publish(entity.availability_topic, "", retain=True)
        entity.mqtt_client.disconnect()
        entity.mqtt_client.loop_stop()
